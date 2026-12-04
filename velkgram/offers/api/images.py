"""`GET /img/{channel}/{message}`: a post's picture, from the stored copy or Telegram's own link."""

from collections.abc import Callable, Iterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse, Response

from velkgram.offers.domain.channel_page import is_telegram_cdn_url
from velkgram.shared.db import Database


def build_images_router(
    *,
    get_conn: Callable[..., Iterator[Database]],
    image_copy: Callable[[int, int], bytes | None],
    post_image_url: Callable[[Database, int, int], str | None],
) -> APIRouter:
    router = APIRouter(tags=["images"])

    @router.get("/img/{channel_id}/{message_id}", include_in_schema=False)
    def post_image(
        channel_id: int,
        message_id: int,
        conn: Annotated[Database, Depends(get_conn)],
    ) -> Response:
        data = image_copy(channel_id, message_id)
        if data is not None:
            return Response(
                data,
                media_type="image/webp",
                headers={
                    "Cache-Control": "private, max-age=2592000, immutable",
                    "X-Content-Type-Options": "nosniff",
                },
            )
        remote = post_image_url(conn, channel_id, message_id)
        if remote is not None and is_telegram_cdn_url(remote):
            return RedirectResponse(remote, status_code=302)
        raise HTTPException(status_code=404)

    return router
