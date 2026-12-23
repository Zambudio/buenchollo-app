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


class TelegramPublicationConflict(ConflictError):
    """El mismo chollo ya está en camino, ya salió o puede que saliera: no se publica nada."""


class TelegramPublicationInProgress(TelegramPublicationConflict):
    def __init__(self) -> None:
        super().__init__("Este chollo se está publicando en el canal principal o se está comprobando si salió. Espera unos minutos.")


class TelegramAlreadyPublished(TelegramPublicationConflict):
    """`code` deja que el panel ofrezca publicarlo otra vez a propósito."""

    def __init__(self, message: str = "Este chollo acaba de salir en el canal principal.") -> None:
        super().__init__(message)
        self.payload = {"code": "ALREADY_PUBLISHED"}


class TelegramUnresolvedDoubt(TelegramAlreadyPublished):
    def __init__(self) -> None:
        super().__init__("Un envío anterior de este chollo quedó sin confirmar. Míralo en el canal y márcalo como revisado en el panel antes de repetirlo.")


class TelegramDoubtNotFound(NotFoundError):
    def __init__(self) -> None:
        super().__init__("Esa publicación ya no está en la lista")
