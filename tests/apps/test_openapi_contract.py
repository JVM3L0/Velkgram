"""`web/openapi.json` is the front's contract: it must match what the app generates."""

from velkgram.apps.openapi_dump import OPENAPI_PATH, build_schema, render


def test_the_committed_openapi_file_matches_the_generated_schema() -> None:
    expected = render(build_schema())
    actual = OPENAPI_PATH.read_text(encoding="utf-8") if OPENAPI_PATH.exists() else ""
    assert actual == expected, (
        "web/openapi.json is out of date: run `uv run python -m velkgram.apps.openapi_dump`"
    )


def test_the_schema_holds_only_api_paths_and_the_models_they_use() -> None:
    schema = build_schema()
    assert schema["paths"], "no /api/v1 path in the schema"
    assert all(p.startswith("/api/v1/") for p in schema["paths"])
    assert not [n for n in schema["components"]["schemas"] if n.startswith("Body_")]
