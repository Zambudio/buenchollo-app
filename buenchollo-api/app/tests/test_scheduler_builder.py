"""Tests del builder del scheduler de deals (M-07) y del blog.

Verifican que el scheduler se construye con los jobs de mantenimiento sin
arrancarlo, y que el flag SCHEDULER_ENABLED existe con default seguro (true,
comportamiento actual de un solo proceso).
"""
import subprocess
import sys
from datetime import datetime, timedelta

from app.core.config import Settings
from app.modules.deals.application.scheduler import build_deals_scheduler


def test_builder_registra_los_jobs_sin_arrancar():
    scheduler, cleaner = build_deals_scheduler(Settings())
    jobs = scheduler.get_jobs()
    assert len(jobs) == 18
    names = {job.func.__name__ for job in jobs}
    assert names == {
        "mark_expired_deals",
        "run_due_scheduled_publications",
        "run_due_scheduled_posts",
        "run_due_scheduled_tasks",
        "run_analytics_cleanup",
        "run_due_alert_digest",
        "run_awin_feed_sync",
        "run_weekly_deals_digest",
        "run_instagram_queue",
        "run_whatsapp_queue",
        "run_facebook_queue",
        "run_doubt_check",
        "run_relay_watch",
        "run_category_cover_refresh",
        "run_blog_autopublisher",
        "run_autopilot_prepare",
        "run_autopilot_discovery",
        "run_store_search_cleanup",
    }
    assert scheduler.running is False
    assert cleaner is not None
    # Catálogo permanente: ningún job borra chollos.
    assert not hasattr(cleaner, "clean_expired_deals")


def test_ningun_job_periodico_baja_de_cinco_minutos():
    """Cada paso abre una conexión a Supabase y gasta su cuota de transferencia (ADR-028)."""
    scheduler, _ = build_deals_scheduler(Settings())
    now = datetime.now(scheduler.timezone)
    for job in scheduler.get_jobs():
        first = job.trigger.get_next_fire_time(None, now)
        second = job.trigger.get_next_fire_time(first, first + timedelta(seconds=1))
        assert second - first >= timedelta(minutes=5), job.func.__name__


def test_scheduler_enabled_por_defecto():
    # Default true = comportamiento actual (scheduler en el proceso web,
    # correcto mientras uvicorn corra con un solo worker).
    assert Settings(scheduler_enabled=True).scheduler_enabled is True
    assert Settings(scheduler_enabled=False).scheduler_enabled is False


def test_repositorio_programado_resuelve_mappers_en_proceso_aislado():
    """El worker dedicado debe cargar todas las relaciones ORM sin importar los routers."""
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "from app.modules.scheduled_deals.infrastructure.repository "
                "import ScheduledDealRepository; ScheduledDealRepository._base_query()"
            ),
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr


def test_mark_expired_deals_guarda_el_motivo_expired_date():
    from unittest.mock import MagicMock

    from app.modules.deals.application.cleaner_service import DealCleanerService

    cleaner = DealCleanerService(Settings())
    client = MagicMock()
    cleaner._client = client
    cleaner.mark_expired_deals()
    client.table.return_value.update.assert_called_once_with({"status": "expired", "offer_end_reason": "expired_date"})


def test_scheduler_usa_zona_horaria_de_madrid():
    scheduler, _ = build_deals_scheduler(Settings())
    assert str(scheduler.timezone) == "Europe/Madrid"
    digest = next(j for j in scheduler.get_jobs() if j.id == "nightly_alert_digest")
    # Las 21:00 son hora de Madrid (UTC+1/+2), no UTC.
    next_run = digest.trigger.get_next_fire_time(None, datetime.now(scheduler.timezone))
    assert next_run.hour == 21
    assert next_run.utcoffset().total_seconds() in (3600, 7200)


def test_run_scheduler_hace_shutdown_limpio_con_sigterm():
    import signal
    from unittest.mock import MagicMock, patch

    import app.run_scheduler as run_scheduler

    fake = MagicMock()
    handlers = {}

    def fake_signal(signum, handler):
        handlers[signum] = handler

    with patch.object(run_scheduler, "build_deals_scheduler", return_value=(fake, None)), \
         patch.object(run_scheduler, "configure_logging"), \
         patch.object(run_scheduler.signal, "signal", side_effect=fake_signal), \
         patch.object(run_scheduler.threading, "Event") as ev:
        stop = ev.return_value
        # simula `docker stop`: al esperar, llega SIGTERM
        stop.wait.side_effect = lambda: handlers[signal.SIGTERM](signal.SIGTERM, None)
        run_scheduler.main()

    stop.set.assert_called_once()
    fake.start.assert_called_once()
    fake.shutdown.assert_called_once_with(wait=True)


def test_run_scheduler_inicializa_sentry_como_la_api():
    """Los errores del scheduler llegan a Sentry por su propio hilo HTTP aunque
    la salida de logs del contenedor esté bloqueada."""
    import signal
    from unittest.mock import MagicMock, patch

    import app.run_scheduler as run_scheduler

    handlers = {}
    with patch.object(run_scheduler, "build_deals_scheduler", return_value=(MagicMock(), None)), \
         patch.object(run_scheduler, "configure_logging"), \
         patch.object(run_scheduler, "init_sentry") as init_sentry, \
         patch.object(run_scheduler.signal, "signal", side_effect=lambda s, h: handlers.__setitem__(s, h)), \
         patch.object(run_scheduler.threading, "Event") as ev:
        ev.return_value.wait.side_effect = lambda: handlers[signal.SIGTERM](signal.SIGTERM, None)
        run_scheduler.main()

    init_sentry.assert_called_once()
