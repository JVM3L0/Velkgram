"""Whether a user may still receive alerts (exists and is enabled)."""

from typing import Protocol


class ActiveUsers(Protocol):
    def is_active(self, user_id: int) -> bool: ...
