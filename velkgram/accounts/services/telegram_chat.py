"""Telegram chat ids and test-alert failures: parsing and pt-BR texts, shared by pages and API."""

NEEDS_START = frozenset({"UserIsBlockedError", "PeerIdInvalidError", "ValueError", "needs_start"})
BAD_CHAT = "Informe o seu id do Telegram (só números, veja @userinfobot)"
MAX_CHAT_ID = 2**63 - 1
INVALID = object()


def parse_chat_id(raw: str) -> object:
    """Blank clears the id, digits set it, anything else is `INVALID`."""
    text = raw.strip()
    if not text:
        return None
    if not text.isascii() or not text.isdigit():
        return INVALID
    value = int(text)
    return value if 0 < value <= MAX_CHAT_ID else INVALID


def describe_test_failure(code: str) -> str:
    if code in NEEDS_START:
        return "Abra o bot no Telegram e toque em Iniciar, depois tente de novo"
    if code == "disabled":
        return "O envio pelo Telegram não está ativado neste servidor"
    return f"Falha ao enviar o alerta de teste ({code})"
