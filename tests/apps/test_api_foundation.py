"""The `/api/v1` layer: router mounting and import boundaries."""

from velkgram.apps.web.api import API_PREFIX, build_api_router


def test_the_api_router_lives_under_api_v1() -> None:
    assert API_PREFIX == "/api/v1"
    assert build_api_router().prefix == "/api/v1"
