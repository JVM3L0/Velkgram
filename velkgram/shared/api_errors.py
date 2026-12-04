"""The error every `/api/v1` route raises; the web app turns it into the JSON error shape."""


class ApiError(Exception):
    """An error with a stable `code` for programs and a pt-BR `message` for people."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        fields: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.fields = fields or {}
