"""Writes the `/api/v1` OpenAPI document to `web/openapi.json` (the front's contract).

Run `uv run python -m velkgram.apps.openapi_dump` after any change to an API schema or route.
"""

import json
import sys
import tempfile
from pathlib import Path
from typing import Any

from velkgram.alerting.adapters.vapid_keys import generate_vapid_keys
from velkgram.apps.web.api import api_schema
from velkgram.apps.web.main import create_app
from velkgram.shared.config import Settings

OPENAPI_PATH = Path(__file__).resolve().parents[2] / "web" / "openapi.json"


def build_schema() -> dict[str, Any]:
    """The schema of an app built on a throwaway database (the schema never reads it)."""
    with tempfile.TemporaryDirectory() as tmp:
        # Push is configured with a throwaway key pair so its routes (mounted only then) are in
        # the contract.
        private, public = generate_vapid_keys()
        settings = Settings(
            db_path=Path(tmp) / "schema.db",
            web_secret_key="schema-only",
            vapid_private_key=private,
            vapid_public_key=public,
            vapid_subject="mailto:schema@example.invalid",
        )
        return api_schema(create_app(settings))


def render(schema: dict[str, Any]) -> str:
    return json.dumps(schema, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main() -> int:
    OPENAPI_PATH.parent.mkdir(parents=True, exist_ok=True)
    OPENAPI_PATH.write_text(render(build_schema()), encoding="utf-8")
    sys.stdout.write(f"wrote {OPENAPI_PATH}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
