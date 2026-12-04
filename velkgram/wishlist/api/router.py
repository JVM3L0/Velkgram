"""`/wishes`: the signed-in user's wish list."""

from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Annotated

from fastapi import APIRouter, Depends, Response

from velkgram.accounts import User
from velkgram.shared.api_errors import ApiError
from velkgram.shared.api_ids import parse_id
from velkgram.shared.db import Database
from velkgram.wishlist import InvalidWish, Wish, WishCommands, WishRepository
from velkgram.wishlist.api.schemas import (
    EnabledIn,
    WishIn,
    WishOut,
    WishStatsOut,
    WishUpdateIn,
)

_NOT_FOUND = "Desejo não encontrado"
# The domain reports a pt-BR sentence; the field it belongs to is told apart here.
_FIELD_OF = {
    "Informe um nome": "name",
    "Informe ao menos um termo obrigatório": "required_terms",
    "Preço máximo deve ser maior que zero": "max_price_cents",
}


@dataclass(frozen=True, slots=True)
class WishStats:
    """What the list shows next to a wish; the app builds it from the offers module."""

    last_price_cents: int | None
    match_count: int
    recent_prices_cents: tuple[int, ...]


def _terms(raw: Sequence[str]) -> tuple[str, ...]:
    return tuple(t.strip() for t in raw if t.strip())


def _invalid(exc: InvalidWish) -> ApiError:
    field = _FIELD_OF.get(exc.message_pt)
    return ApiError(400, "invalid_wish", exc.message_pt, {field: exc.message_pt} if field else None)


def _out(w: Wish, stats: WishStats | None = None) -> WishOut:
    recent = stats.recent_prices_cents if stats else ()
    return WishOut(
        id=w.id or 0,
        name=w.name,
        required_terms=list(w.required_terms),
        excluded_terms=list(w.excluded_terms),
        max_price_cents=w.max_price_cents,
        enabled=w.enabled,
        stats=None
        if stats is None
        else WishStatsOut(
            last_price_cents=stats.last_price_cents,
            previous_price_cents=recent[-2] if len(recent) > 1 else None,
            match_count=stats.match_count,
            recent_prices_cents=list(recent),
        ),
    )


def build_wishes_router(
    *,
    get_conn: Callable[..., Iterator[Database]],
    current_user: Callable[..., User],
    make_repo: Callable[[Database], WishRepository],
    summaries: Callable[[Database, Sequence[int]], Mapping[int, WishStats]],
    on_deleted: Callable[[Database, int], None],
) -> APIRouter:
    router = APIRouter(tags=["wishes"])

    def owned(repo: WishRepository, raw_id: str, user: User) -> Wish:
        """The user's own wish; someone else's looks exactly like one that does not exist."""
        wish_id = parse_id(raw_id)
        wish = repo.get(wish_id) if wish_id else None
        if wish is None or wish.user_id != user.id:
            raise ApiError(404, "not_found", _NOT_FOUND)
        return wish

    @router.get("/wishes", response_model=list[WishOut])
    def list_wishes(
        conn: Annotated[Database, Depends(get_conn)],
        user: Annotated[User, Depends(current_user)],
    ) -> list[WishOut]:
        # Stable sort: paused wishes sink, each group keeps the repository order.
        wishes = sorted(make_repo(conn).list_for_user(user.id or 0), key=lambda w: not w.enabled)
        stats = summaries(conn, [w.id for w in wishes if w.id is not None])
        return [_out(w, stats.get(w.id or 0) or WishStats(None, 0, ())) for w in wishes]

    @router.post("/wishes", response_model=WishOut, status_code=201)
    def create(
        body: WishIn,
        conn: Annotated[Database, Depends(get_conn)],
        user: Annotated[User, Depends(current_user)],
    ) -> WishOut:
        try:
            wish = WishCommands(make_repo(conn)).create(
                body.name,
                _terms(body.required_terms),
                _terms(body.excluded_terms),
                body.max_price_cents,
                body.enabled,
                user_id=user.id or 0,
            )
        except InvalidWish as exc:
            raise _invalid(exc) from exc
        return _out(wish)

    @router.get("/wishes/{wish_id}", response_model=WishOut)
    def get(
        wish_id: str,
        conn: Annotated[Database, Depends(get_conn)],
        user: Annotated[User, Depends(current_user)],
    ) -> WishOut:
        return _out(owned(make_repo(conn), wish_id, user))

    @router.put("/wishes/{wish_id}", response_model=WishOut)
    def update(
        wish_id: str,
        body: WishUpdateIn,
        conn: Annotated[Database, Depends(get_conn)],
        user: Annotated[User, Depends(current_user)],
    ) -> WishOut:
        repo = make_repo(conn)
        current = owned(repo, wish_id, user)
        updated = replace(
            current,
            name=body.name.strip(),
            required_terms=_terms(body.required_terms),
            excluded_terms=_terms(body.excluded_terms),
            max_price_cents=body.max_price_cents,
            enabled=current.enabled if body.enabled is None else body.enabled,
        )
        try:
            WishCommands(repo).update(updated)
        except InvalidWish as exc:
            raise _invalid(exc) from exc
        return _out(updated)

    @router.put("/wishes/{wish_id}/enabled", response_model=WishOut)
    def set_enabled(
        wish_id: str,
        body: EnabledIn,
        conn: Annotated[Database, Depends(get_conn)],
        user: Annotated[User, Depends(current_user)],
    ) -> WishOut:
        repo = make_repo(conn)
        current = owned(repo, wish_id, user)
        WishCommands(repo).toggle(current.id or 0, body.enabled)
        return _out(replace(current, enabled=body.enabled))

    @router.delete("/wishes/{wish_id}", status_code=204)
    def delete(
        wish_id: str,
        conn: Annotated[Database, Depends(get_conn)],
        user: Annotated[User, Depends(current_user)],
    ) -> Response:
        repo = make_repo(conn)
        wish = owned(repo, wish_id, user)
        WishCommands(repo).delete(wish.id or 0)
        on_deleted(conn, wish.id or 0)
        return Response(status_code=204)

    return router
