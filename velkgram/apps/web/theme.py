"""Theme modes and the `theme` cookie (it keeps the choice for the server-side `GET /me`)."""

THEME_MODES = ("system", "dark", "light")
THEME_COOKIE = "theme"
THEME_MAX_AGE = 31536000  # one year

# Cookie values from the retired themes map to the nearest of the two that remain.
_LEGACY = {
    "mocha": "dark",
    "macchiato": "dark",
    "frappe": "dark",
    "gruvbox-dark": "dark",
    "latte": "light",
    "gruvbox-light": "light",
}


def theme_classes(mode: str | None) -> str:
    """`dark` or `light` for a theme cookie value (retired names mapped); anything else is ""."""
    mode = _LEGACY.get(mode or "", mode)
    return mode if mode in ("dark", "light") else ""
