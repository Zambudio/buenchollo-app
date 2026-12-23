"""Excepciones de dominio del módulo telegram."""
from app.core.exceptions import ConflictError, NotFoundError, ServiceUnavailableError, ValidationError


class TelegramNotConfigured(ServiceUnavailableError):
    def __init__(self) -> None:
        super().__init__("Telegram no configurado. Añade TELEGRAM_BOT_TOKEN al .env")


class TelegramChannelNotConfigured(ServiceUnavailableError):
    def __init__(self) -> None:
        super().__init__("No hay canal Telegram configurado. Añade TELEGRAM_MAIN_CHANNEL_ID al .env")


class TelegramNotifyPayloadInvalid(ValidationError):
    """El status original de este error era 422, no el 400 por defecto de ValidationError."""

    http_status = 422

    def __init__(self) -> None:
        super().__init__("Se requiere 'text' o bien 'title' + 'current_price'")


class TelegramSendFailed(ServiceUnavailableError):
    def __init__(self) -> None:
        super().__init__("Error al enviar a Telegram. Revisa los logs del servidor.")


class TelegramPublicationInProgress(ConflictError):
    def __init__(self) -> None:
        super().__init__("Este chollo se está publicando en el canal principal o se está comprobando si salió. Espera unos minutos.")


class TelegramAlreadyPublished(ConflictError):
    """`code` deja que el panel ofrezca publicarlo otra vez a propósito."""

    def __init__(self) -> None:
        super().__init__("Este chollo acaba de salir en el canal principal, o puede que haya salido. Míralo antes de repetirlo.")
        self.payload = {"code": "ALREADY_PUBLISHED"}


class TelegramDoubtNotFound(NotFoundError):
    def __init__(self) -> None:
        super().__init__("Esa publicación ya no está en la lista")
