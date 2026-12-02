import time

from velkgram.alerting.domain.push import PushSubscription


class FakePushSender:
    """Records sends; `outcomes` maps an endpoint to the exception to raise (None: success)."""

    def __init__(self, outcomes: dict[str, Exception | None] | None = None, delay_s: float = 0.0):
        self.outcomes = outcomes or {}
        self.delay_s = delay_s
        self.sent: list[tuple[str, str]] = []

    def send(self, subscription: PushSubscription, payload: str) -> None:
        if self.delay_s:
            time.sleep(self.delay_s)
        error = self.outcomes.get(subscription.endpoint)
        if error is not None:
            raise error
        self.sent.append((subscription.endpoint, payload))
