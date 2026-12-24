"""Job de mantenimiento de la tarea programada de revisión de precios.

Mismo patrón que `scheduled_deals/application/publication_worker.py`:
engine dedicado con NullPool (proceso de fondo, no el pool del web),
envuelto en `asyncio.run()` porque APScheduler (BackgroundScheduler) sólo
llama funciones síncronas. El bucle de "qué tareas tocan" vive en
`_execute_due_tasks`, separado de la creación del engine/sesión, para
poder testearlo con fakes en vez de mockear SQLAlchemy (mismo motivo por
el que `ScheduledPublicationWorker.process_due` es una clase aparte).
"""
import asyncio
import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.core.config import Settings
from app.core.jobs import SCHEDULER_TIMEZONE, job_session
from app.modules.catalog.application.reactivation_notifier import notifiable_events
from app.modules.scheduled_tasks.application.factory import build_reactivation_notifier, build_task_handlers
from app.modules.scheduled_tasks.application.scheduled_task_service import (
    ScheduledTaskService,
    is_task_due,
)
from app.modules.scheduled_tasks.domain.exceptions import TaskAlreadyRunningError
from app.modules.scheduled_tasks.infrastructure.repository import ScheduledTaskRepository

logger = logging.getLogger(__name__)


async def _execute_due_tasks(repo, service, session, now_local: datetime, notifier=None) -> int:
    """Comitea tras cada tarea (éxito o fallo ya capturado) en vez de una
    única vez al final: si la tarea A deja la sesión en estado
    rollback-required y eso no se recupera limpiamente, un solo commit final
    podría tirar también el trabajo ya bueno de la tarea B (ver finding 8).

    Los ids de las tareas debidas se calculan todos de una vez, antes del
    bucle que llama a `run_automatic`: si una tarea falla con un error
    SQLAlchemy, `run_automatic` hace rollback de la sesión, lo que expira
    TODOS los objetos ORM ya cargados (incluidas las demás tareas de
    `tasks`). Si `is_task_due` se evaluara dentro del bucle, la siguiente
    iteración leería atributos de una tarea ya expirada fuera de contexto
    greenlet y reventaría con MissingGreenlet, fuera del try/except de
    aislamiento por tarea.

    Lo que vuelve a estar en oferta se trata (cola automática + alertas) DESPUÉS del commit
    del run: nunca se anuncia una oferta que luego no quedó guardada. Un
    fallo del aviso se registra y no afecta al resto de tareas."""
    executed = 0
    tasks = await repo.get_enabled_tasks()
    due_task_ids = [task.id for task in tasks if is_task_due(task, now_local)]
    for task_id in due_task_ids:
        run = None
        try:
            run = await service.run_automatic(task_id)
            executed += 1
        except TaskAlreadyRunningError:
            logger.info("Tarea programada %s ya en curso (p. ej. lanzada desde el panel): se omite", task_id)
        except Exception:
            logger.exception("Fallo al ejecutar la tarea programada %s", task_id)
        await session.commit()
        if run is not None and notifier is not None:
            await notify_reactivations(notifier, run, session)
    return executed


async def notify_reactivations(notifier, run, session) -> None:
    """Pone en la cola automática lo que vuelve a estar en oferta en un run YA guardado,
    y renueva lo que ya esperaba en ella (por eso se llama aunque no haya cambios).
    Compartida por el worker y por "Ejecutar ahora" del panel: un fallo se
    registra y nunca afecta a lo ya aplicado."""
    events = notifiable_events(run)
    try:
        await notifier.notify(events, datetime.now(timezone.utc))
        await session.commit()
    except Exception:
        logger.exception("Fallo poniendo en cola %d cambio(s) de oferta", len(events))
        await session.rollback()


def _build_service(session, settings: Settings) -> tuple[ScheduledTaskRepository, ScheduledTaskService]:
    """Cablea repo + servicio con sus dependencias, aislado de la creación del
    engine/sesión (mismo motivo que `_execute_due_tasks`): así un test puede
    verificar el cableado con un fake de sesión, sin BD real. Antes esto vivía
    inline dentro del try/except de `_run`, que se tragaba cualquier error de
    importación — un `DealRepository` sin importar (import perdido al extraer
    `build_task_handlers` a factory.py) reventaba cada tick automático con
    NameError y la tarea no se ejecutaba nunca sola."""
    repo = ScheduledTaskRepository(session)
    handlers = build_task_handlers(session, settings)
    service = ScheduledTaskService(repo, handlers, session)
    return repo, service


async def _run(settings: Settings) -> int:
    if not settings.database_url:
        logger.error("DATABASE_URL no configurada para el worker de tareas programadas")
        return 0

    async with job_session(settings) as session:
        # El cableado queda FUERA del try (TD-19): un import roto o una
        # dependencia mal construida es un fallo de despliegue, no de una
        # tarea concreta, y debe propagarse para que APScheduler lo marque
        # como error del job y llegue a Sentry en lugar de quedar como una
        # línea más en los logs en cada tick.
        repo, service = _build_service(session, settings)
        notifier = build_reactivation_notifier(session, settings)
        try:
            # Hora de Madrid explícita: el contenedor corre en UTC y `run_hour`
            # se configura en el panel en hora española.
            now_local = datetime.now(ZoneInfo(SCHEDULER_TIMEZONE))
            return await _execute_due_tasks(repo, service, session, now_local, notifier)
        except Exception:
            await session.rollback()
            logger.exception("Fallo global del worker de tareas programadas")
            return 0


def run_due_scheduled_tasks(settings: Settings) -> int:
    return asyncio.run(_run(settings))
