import pytest

from velkgram.alerting.domain.push import is_allowed_endpoint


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
