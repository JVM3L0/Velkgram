"""Shared web dependencies: per-request DB connection and the login guards."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request

from velkgram.accounts import Role, User, session_stamp
from velkgram.apps.storage import close_database, open_database, user_repo
from velkgram.shared.db import Database

SESSION_KEY = "user_id"
STAMP_KEY = "pwv"


def get_conn(request: Request) -> Iterator[Database]:
    engine = request.app.state.engine
    if engine is not None:  # Postgres: the engine pools its own connections
        yield engine
        return
    conn = open_database(request.app.state.settings)
    try:
        yield conn
    finally:
        close_database(conn)


def start_session(request: Request, user: User) -> None:
    """A fresh session for `user`, tied to the current password (a new one ends other sessions)."""
    request.session.clear()  # never keep another account's session data
    request.session[SESSION_KEY] = user.id
    request.session[STAMP_KEY] = session_stamp(user.password_hash)


def session_user(request: Request, conn: Database) -> User | None:
    """The user the session belongs to, or None (and the session is cleared) when it is stale.

    Stale: the user is gone or disabled, cannot log in, or changed the password since.
    """
    user_id = request.session.get(SESSION_KEY)
    user = user_repo(conn).get(user_id) if isinstance(user_id, int) else None
    if (
        user is None
        or not user.enabled
        or not user.password_hash
        or request.session.get(STAMP_KEY) != session_stamp(user.password_hash)
    ):
        request.session.clear()
        return None
    request.state.user = user
    return user


def _to_login(request: Request) -> HTTPException:
    if request.headers.get("HX-Request") == "true":
        # HTMX would swap a redirected login page into the target; navigate instead.
        return HTTPException(status_code=401, headers={"HX-Redirect": "/login"})
    return HTTPException(status_code=303, headers={"Location": "/login"})


def require_user(request: Request, conn: Annotated[Database, Depends(get_conn)]) -> User:
    """The logged-in user, loaded on every request; redirect (303) to /login otherwise.

    A user disabled or removed after logging in loses the session on the next request.
    """
    user = session_user(request, conn)
    if user is None:
        raise _to_login(request)
    return user


def require_admin(user: Annotated[User, Depends(require_user)]) -> User:
    """Like `require_user`, but only for administrators (403 for everyone else)."""
    if user.role is not Role.ADMIN:
        raise HTTPException(status_code=403, detail="Acesso restrito ao administrador")
    return user
