"""Independent registry traversal for live tests. Deliberately not the production client."""

import time
from typing import Any

import httpx

BASE = "https://clinicaltrials.gov/api/v2"


def independent_fetch(params: dict[str, Any]) -> tuple[list[dict[str, Any]], int, int]:
    """Minimal cursor traversal written for the test, paced politely."""
    records, pages, total, token = [], 0, None, None
    with httpx.Client(timeout=30) as http:
        while True:
            query = dict(params)
            if token:
                query["pageToken"] = token
                query.pop("countTotal", None)
            for attempt in range(5):
                response = http.get(f"{BASE}/studies", params=query)
                if response.status_code != 429:
                    break
                time.sleep(float(response.headers.get("Retry-After", 5 * (attempt + 1))))
            response.raise_for_status()
            body = response.json()
            pages += 1
            total = body.get("totalCount", total)
            records.extend(body["studies"])
            token = body.get("nextPageToken")
            if not token:
                return records, pages, total
            time.sleep(1.0)
