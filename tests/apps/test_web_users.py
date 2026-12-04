from pathlib import Path

from tests.apps.web_support import PASSWORD, login, make_client, make_settings
from velkgram.accounts import Role, UserCommands
from velkgram.accounts.adapters.sqlite.repository import SqliteUserRepository
from velkgram.apps.web.auth import hash_password, verify_password
from velkgram.shared.adapters.clock_system import SystemClock
from velkgram.shared.db import connect


def _commands(tmp_path: Path) -> UserCommands:
    conn = connect(make_settings(tmp_path).db_path)
    return UserCommands(SqliteUserRepository(conn), SystemClock(), hash_password, verify_password)


def test_a_second_user_logs_in_with_their_own_credentials(tmp_path: Path) -> None:
    client = make_client(tmp_path, login=False)
    _commands(tmp_path).create("ana", "senha-da-ana", Role.USER)
    assert login(client, "ANA", "senha-da-ana").status_code == 200
    assert client.get("/api/v1/me").json()["user"]["username"] == "ana"


def test_unknown_user_and_wrong_password_give_the_same_error(tmp_path: Path) -> None:
    client = make_client(tmp_path, login=False)
    unknown = login(client, "ghost", "whatever1")
    wrong = login(client, "admin", "whatever1")
    assert (unknown.status_code, wrong.status_code) == (401, 401)
    assert unknown.json() == wrong.json()
    assert wrong.json()["error"]["message"] == "Usuário ou senha incorretos"


def test_a_disabled_user_loses_the_session_on_the_next_request(tmp_path: Path) -> None:
    client = make_client(tmp_path, login=False)
    commands = _commands(tmp_path)
    ana = commands.create("ana", "senha-da-ana", Role.USER)
    login(client, "ana", "senha-da-ana")
    assert client.get("/api/v1/me").status_code == 200
    commands.set_enabled(ana.id or 0, False)
    response = client.get("/api/v1/me")
    assert response.status_code == 401 and response.json()["error"]["code"] == "unauthenticated"


def test_the_admin_is_filled_from_the_environment_at_startup(tmp_path: Path) -> None:
    make_client(tmp_path, login=False)  # create_app seeds the admin from WEB_PASSWORD_HASH
    conn = connect(make_settings(tmp_path).db_path)
    admin = SqliteUserRepository(conn).get(1)
    assert admin is not None
    assert verify_password(admin.password_hash, PASSWORD)


def test_a_user_whose_row_vanished_is_logged_out(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    conn = connect(make_settings(tmp_path).db_path)
    conn.execute("UPDATE users SET enabled = 0")
    conn.commit()
    assert client.get("/api/v1/me").status_code == 401
