"""Generate the HTTP and provider-neutral plan schema artifacts."""

import json
from pathlib import Path

from app.main import app
from app.schemas.plan import Plan

ROOT = Path(__file__).resolve().parents[1]
for filename, schema in [
    ("openapi.json", app.openapi()),
    ("plan.schema.json", Plan.model_json_schema()),
]:
    (ROOT / "docs" / filename).write_text(
        json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
