"""The `/api/v1` router: the one place the modules' `api/` routers are mounted."""

from fastapi import APIRouter

API_PREFIX = "/api/v1"


def build_api_router() -> APIRouter:
    """Router every module's `api/` router is included into; mounted by `create_app`."""
    return APIRouter(prefix=API_PREFIX)
