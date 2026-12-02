import base64

import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from velkgram.apps.cli import main
from velkgram.shared.config import load_settings


def _b64url_decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _printed_keys(out: str) -> dict[str, str]:
    pairs = (line.split("=", 1) for line in out.splitlines() if line.startswith("VAPID_"))
    return {name: value for name, value in pairs}


def test_vapid_keys_prints_a_pair_that_settings_accept(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["vapid-keys"]) == 0
    out = capsys.readouterr().out
    keys = _printed_keys(out)
    assert set(keys) == {"VAPID_PRIVATE_KEY", "VAPID_PUBLIC_KEY"}
    s = load_settings({**keys, "VAPID_SUBJECT": "mailto:owner@example.com"})
    assert s.push_enabled
    assert "VAPID_SUBJECT" in out  # the reminder to set it


def test_vapid_public_key_belongs_to_the_private_key(
    capsys: pytest.CaptureFixture[str],
) -> None:
    main(["vapid-keys"])
    keys = _printed_keys(capsys.readouterr().out)
    private = ec.derive_private_key(
        int.from_bytes(_b64url_decode(keys["VAPID_PRIVATE_KEY"])), ec.SECP256R1()
    )
    point = private.public_key().public_numbers()
    expected = b"\x04" + point.x.to_bytes(32) + point.y.to_bytes(32)
    assert _b64url_decode(keys["VAPID_PUBLIC_KEY"]) == expected


def test_each_run_generates_a_new_pair(capsys: pytest.CaptureFixture[str]) -> None:
    main(["vapid-keys"])
    first = _printed_keys(capsys.readouterr().out)
    main(["vapid-keys"])
    second = _printed_keys(capsys.readouterr().out)
    assert first["VAPID_PRIVATE_KEY"] != second["VAPID_PRIVATE_KEY"]


def test_cli_help_lists_vapid_keys(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["--help"])
    assert "vapid-keys" in capsys.readouterr().out
