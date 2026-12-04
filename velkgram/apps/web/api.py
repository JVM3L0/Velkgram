"""The `/api/v1` router: the one place the modules' `api/` routers are mounted."""

from fastapi import APIRouter, Depends

from velkgram.apps.web.api_support import API_PREFIX, csrf_guard


def build_api_router() -> APIRouter:
    """Router every module's `api/` router is included into; mounted by `create_app`.

    The CSRF guard is a router-level dependency, so a route added later cannot skip it.
    """
    return APIRouter(prefix=API_PREFIX, dependencies=[Depends(csrf_guard)])
