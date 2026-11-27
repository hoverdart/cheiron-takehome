"""FastAPI transport for the v1 registry analytics contract."""

import asyncio
import logging
import os
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path
from uuid import uuid4

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .errors import ServiceError
from .interfaces import Planner, Registry
from .provider import MODEL, OpenAIPlanner
from .registry import ClinicalTrialsClient, scope_error
from .schemas.request import QueryRequest
from .schemas.response import ErrorBody, ErrorResponse, HealthResponse, QueryResponse
from .service import QueryService

ERROR_STATUSES = (422, 502, 503, 504, 500)
QUERY_PATH = "/api/v1/query"
QUERY_DEADLINE = 60
MAX_INFLIGHT = 4
MAX_REQUEST_BYTES = 64 * 1024
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
LOGGER = logging.getLogger(__name__)


def error_response(error: ServiceError) -> JSONResponse:
    body = ErrorResponse(
        error=ErrorBody(
            code=error.code,
            message=error.message,
            clarification=error.clarification,
            request_id=uuid4().hex,
        )
    )
    return JSONResponse(status_code=error.status, content=body.model_dump(mode="json"))


class LimitQueryBody:
    """Read a bounded body before FastAPI parses it, then replay it once."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] != QUERY_PATH or scope["method"] != "POST":
            await self.app(scope, receive, send)
            return
        body = bytearray()
        try:
            async with asyncio.timeout(5):
                while True:
                    event = await receive()
                    if event["type"] == "http.disconnect":
                        return
                    chunk = event.get("body", b"")
                    if len(body) + len(chunk) > MAX_REQUEST_BYTES:
                        error = ServiceError(
                            422, "INVALID_REQUEST", "The query request is too large."
                        )
                        await error_response(error)(scope, receive, send)
                        return
                    body.extend(chunk)
                    if not event.get("more_body", False):
                        break
        except TimeoutError:
            error = ServiceError(504, "TIMEOUT", "The query body did not arrive in time.")
            await error_response(error)(scope, receive, send)
            return

        first = True

        async def replay() -> Message:
            nonlocal first
            if first:
                first = False
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self.app(scope, replay, send)


async def wait_for_disconnect(request: Request) -> None:
    while (await request.receive())["type"] != "http.disconnect":
        continue


async def execute(request: Request, query: QueryRequest, service: QueryService) -> Response:
    """An abandoned HTTP request cancels planning, retries, and registry reads."""
    work = asyncio.create_task(service.run(query))
    disconnect = asyncio.create_task(wait_for_disconnect(request))
    try:
        async with asyncio.timeout(QUERY_DEADLINE):
            done, _ = await asyncio.wait((work, disconnect), return_when=asyncio.FIRST_COMPLETED)
            if work not in done:
                return Response(status_code=204)
            result = work.result()
            body = result.model_dump_json().encode("utf-8")
            if len(body) > MAX_RESPONSE_BYTES:
                raise scope_error("The complete visualization exceeds the response byte budget.")
            return Response(body, media_type="application/json")
    except TimeoutError:
        raise ServiceError(504, "TIMEOUT", "The query exceeded its execution deadline.") from None
    finally:
        for task in (work, disconnect):
            if not task.done():
                task.cancel()
        await asyncio.gather(work, disconnect, return_exceptions=True)


def create_app(*, planner: Planner | None = None, registry: Registry | None = None) -> FastAPI:
    """Inject the external boundaries when running deterministic offline checks."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with AsyncExitStack() as stack:
            planner_impl = planner
            registry_impl = registry
            if planner_impl is None:
                load_dotenv(Path(__file__).resolve().parents[2] / ".env", interpolate=False)
                http = await stack.enter_async_context(
                    httpx.AsyncClient(timeout=httpx.Timeout(18, connect=4), trust_env=False)
                )
                planner_impl = OpenAIPlanner(
                    http, os.getenv("OPENAI_API_KEY"), os.getenv("OPENAI_MODEL", MODEL)
                )
            if registry_impl is None:
                http = await stack.enter_async_context(
                    httpx.AsyncClient(timeout=httpx.Timeout(10, connect=4), trust_env=False)
                )
                registry_impl = ClinicalTrialsClient(http)
            app.state.query_service = QueryService(planner_impl, registry_impl)
            yield

    api = FastAPI(
        title="ClinicalTrials.gov Query-to-Visualization", version="1.0.0", lifespan=lifespan
    )
    api.add_middleware(LimitQueryBody)
    if planner is not None and registry is not None:
        api.state.query_service = QueryService(planner, registry)
    inflight = asyncio.Semaphore(MAX_INFLIGHT)

    @api.exception_handler(ServiceError)
    async def service_error(_request: Request, error: ServiceError) -> JSONResponse:
        return error_response(error)

    @api.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, _error: RequestValidationError) -> JSONResponse:
        return error_response(
            ServiceError(422, "INVALID_REQUEST", "The request must match the v1 query schema.")
        )

    @api.post(
        QUERY_PATH,
        response_model=QueryResponse,
        responses={status: {"model": ErrorResponse} for status in ERROR_STATUSES},
    )
    async def query(request: Request, query: QueryRequest) -> Response:
        service = getattr(request.app.state, "query_service", None)
        if service is None:
            raise ServiceError(503, "PLANNER_UNAVAILABLE", "Initialize the application lifespan.")
        if inflight.locked():
            raise ServiceError(503, "BUSY", "The query service is at capacity. Try again shortly.")
        async with inflight:
            try:
                return await execute(request, query, service)
            except ServiceError:
                raise
            except Exception as error:
                LOGGER.error("Query execution failed with %s", type(error).__name__)
                raise ServiceError(
                    500, "INTERNAL_ERROR", "The query could not be completed."
                ) from None

    @api.get("/healthz")
    async def health() -> HealthResponse:
        return HealthResponse()

    return api


app = create_app()
