"""Entregas de Telegram que no se sabe si llegaron."""


def in_doubt(bot, *, automatic: bool = False) -> bool:
    """Si el último envío pudo llegar aunque Telegram no lo confirmara: no se repite.

    En lo automático también es una duda la conexión reiniciada: se prefiere
    perder una publicación a repetirla. En lo manual se reintenta."""
    if getattr(bot, "last_delivery_unknown", False) is True:
        return True
    return automatic and getattr(bot, "last_connection_reset", False) is True


def unconfirmed_notice(title: str) -> str:
    return (
        f"⚠️ Publicación sin confirmar: {title}. Telegram no respondió al enviarla. Se da por publicada y no se "
        "reenvía sola: comprueba si salió."
    )
