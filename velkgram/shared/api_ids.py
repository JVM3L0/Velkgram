"""Parsing of ids that arrive as strings in `/api/v1` paths and queries."""

MAX_ID = 2**63 - 1


def parse_id(raw: str | None, *, signed: bool = False) -> int | None:
    """The integer in `raw`, or None when it is not plain ASCII digits or is out of range.

    `str.isdigit` accepts characters such as `²` that `int` rejects, so the check is explicit.
    Telegram channel ids are negative: pass `signed=True` for them.
    """
    if not raw:
        return None
    text = raw[1:] if signed and raw[0] == "-" else raw
    if not (text.isascii() and text.isdecimal()):
        return None
    value = int(raw)
    return value if abs(value) <= MAX_ID else None
