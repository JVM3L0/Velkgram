import json

import pytest

from velkgram.alerting import AlertMessage
from velkgram.alerting.domain.push import is_allowed_endpoint, push_payload


@pytest.mark.parametrize(
    "url",
    [
        "https://fcm.googleapis.com/fcm/send/abc:def",
        "https://updates.push.services.mozilla.com/wpush/v2/gAAA",
        "https://web.push.apple.com/QGxyz",
        "https://wns2-par02p.notify.windows.com/w/?token=abc",
        "https://fcm.googleapis.com:443/fcm/send/abc",
        "HTTPS://FCM.GOOGLEAPIS.COM/fcm/send/abc",
    ],
)
def test_known_push_services_over_https_are_allowed(url: str) -> None:
    assert is_allowed_endpoint(url)


@pytest.mark.parametrize(
    "url",
    [
        "http://fcm.googleapis.com/fcm/send/abc",  # not https
        "https://evil.example/fcm/send/abc",  # unknown host
        "https://127.0.0.1/fcm/send/abc",  # IP literals
        "https://[::1]/fcm/send/abc",
        "https://169.254.169.254/latest/meta-data",
        "https://localhost/x",
        "https://fcm.googleapis.com.evil.example/x",  # lookalike suffix
        "https://evilfcm.googleapis.com/x",  # not a subdomain boundary
        "https://notpush.services.mozilla.com/x",
        "https://push.apple.com.evil.example/x",
        "https://fcm.googleapis.com@evil.example/x",  # userinfo trick
        "https://user:pw@fcm.googleapis.com/x",  # any userinfo
        "https://fcm.googleapis.com:8443/x",  # unusual port
        "https://fcm.googleapis.com:notaport/x",
        "https://fcm.googleapis.com\\@evil.example/x",
        "https://fcm.googleapis.com/x\nHost: evil.example",
        "https://fcm.googleapis.com./x",  # trailing dot is not a known host
        "//fcm.googleapis.com/x",
        "fcm.googleapis.com/x",
        "ftp://fcm.googleapis.com/x",
        "https://",
        "",
        "https://fcm.googleapis.com/" + "a" * 3000,  # absurdly long
    ],
)
def test_everything_else_is_rejected(url: str) -> None:
    assert not is_allowed_endpoint(url)


@pytest.mark.parametrize("value", [None, 42, b"https://fcm.googleapis.com/x", ["https://x"]])
def test_non_strings_are_rejected(value: object) -> None:
    assert not is_allowed_endpoint(value)


def _msg(**kw: object) -> AlertMessage:
    base: dict[str, object] = {
        "wish_name": "RTX 4060",
        "text": "oferta",
        "price_cents": 150000,
        "channel_name": "Promos",
        "link": None,
        "delayed_minutes": None,
    }
    return AlertMessage(**{**base, **kw})  # type: ignore[arg-type]


def test_payload_has_title_body_and_the_alerts_url() -> None:
    data = json.loads(push_payload(_msg(title="Placa de vídeo RTX 4060\nmais texto")))
    assert data == {
        "title": "RTX 4060",
        "body": "Placa de vídeo RTX 4060 · R$ 1.500,00",
        "url": "/alerts",
    }


def test_payload_body_falls_back_to_the_first_text_line() -> None:
    data = json.loads(push_payload(_msg(title="", text="\n  Cupom ABC  \nlinha 2")))
    assert data["body"] == "Cupom ABC · R$ 1.500,00"


def test_payload_omits_the_price_when_unknown_or_already_in_the_title() -> None:
    unknown = json.loads(push_payload(_msg(title="Oferta", price_cents=None)))
    assert unknown["body"] == "Oferta"
    already = json.loads(push_payload(_msg(title="SSD por R$ 1.500,00")))
    assert already["body"] == "SSD por R$ 1.500,00"


def test_payload_body_is_shortened_and_never_empty() -> None:
    long = json.loads(push_payload(_msg(title="x" * 500, price_cents=None)))
    assert len(long["body"]) <= 120 and long["body"].endswith("…")
    empty = json.loads(push_payload(_msg(title="", text="", price_cents=None)))
    assert empty["body"] == "Nova oferta"


def test_payload_is_compact_utf8_json() -> None:
    raw = push_payload(_msg(title="Água"))
    assert "Água" in raw and "\\u" not in raw
