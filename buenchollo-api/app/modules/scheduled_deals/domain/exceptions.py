from app.core.exceptions import ConflictError, NotFoundError, ValidationError


class ScheduledDealNotFound(NotFoundError):
    def __init__(self, identifier: str):
        super().__init__(f"Programacion '{identifier}' no encontrada")


class ScheduledDealNotEditable(ConflictError):
    def __init__(self):
        super().__init__("Solo se pueden modificar programaciones pendientes")


class ScheduledDealBeingSent(ConflictError):
    def __init__(self):
        super().__init__("Se está publicando en este momento")


class DealAlreadyScheduled(ConflictError):
    def __init__(self):
        super().__init__("Este chollo ya tiene una publicacion programada")


class InvalidSchedule(ValidationError):
    pass
