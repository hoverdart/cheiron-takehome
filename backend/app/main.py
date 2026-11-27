"""FastAPI transport for the v1 registry analytics contract."""

from uuid import uuid4

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .errors import ServiceError
from .interfaces import Planner, Registry
from .schemas.request import QueryRequest
from .schemas.response import ErrorBody, ErrorResponse, HealthResponse, QueryResponse

ERROR_STATUSES = (422, 502, 503, 504, 500)


def create_app(*, planner: Planner | None = None, registry: Registry | None = None) -> FastAPI:
    """Inject the external boundaries when running deterministic offline checks."""
    api = FastAPI(title="ClinicalTrials.gov Query-to-Visualization", version="1.0.0")

    @api.exception_handler(ServiceError)
    async def service_error(_request: object, error: ServiceError) -> JSONResponse:
        body = ErrorResponse(
            error=ErrorBody(
                code=error.code,
                message=error.message,
                clarification=error.clarification,
                request_id=uuid4().hex,
            )
        )
        return JSONResponse(status_code=error.status, content=body.model_dump(mode="json"))

    @api.exception_handler(RequestValidationError)
    async def invalid_request(_request: object, _error: RequestValidationError) -> JSONResponse:
        return await service_error(
            _request,
            ServiceError(422, "INVALID_REQUEST", "The request must match the v1 query schema."),
        )

    @api.get("/healthz")
    async def health() -> HealthResponse:
        return HealthResponse()

    @api.post(
        "/api/v1/query",
        response_model=QueryResponse,
        responses={status: {"model": ErrorResponse} for status in ERROR_STATUSES},
    )
    async def query(request: QueryRequest) -> QueryResponse:
        raise ServiceError(503, "PLANNER_UNAVAILABLE", "Query execution is not connected yet.")

    return api


app = create_app()
