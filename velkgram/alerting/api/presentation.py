"""What the alerts API shows of an alert: the status words, error notes and what it points at."""

from velkgram.alerting import Alert, AlertKind, AlertStatus

STATUS_PT = {
    AlertStatus.sent: "enviado",
    AlertStatus.failed: "falhou",
    AlertStatus.pending: "pendente",
    AlertStatus.expired: "expirado",
}


ERROR_NOTES = {
    "no_chat": "Telegram não configurado: informe o seu id em Perfil para receber alertas",
}


def coupon_codes(alert: Alert) -> list[str]:
    """Codes live after the third ':' of the `wcc:<wish>:<store>:<codes>` dedup key."""
    if alert.kind is not AlertKind.coupon:
        return []
    for key in alert.dedup_keys:
        if key.startswith("wcc:"):
            parts = key.split(":", 3)
            return [c for c in parts[3].split(",") if c] if len(parts) == 4 else []
    return []


def offer_pair(alert: Alert) -> tuple[int, int]:
    if (
        alert.kind is AlertKind.coupon
        and alert.offer_channel_id is not None
        and alert.offer_message_id is not None
    ):
        return alert.offer_channel_id, alert.offer_message_id
    return alert.channel_id, alert.message_id
