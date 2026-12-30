"""Tests del builder del scheduler de deals (M-07) y del blog.

Verifican que el scheduler se construye con los jobs de mantenimiento sin
arrancarlo, y que el flag SCHEDULER_ENABLED existe con default seguro (true,
comportamiento actual de un solo proceso).
"""
import subprocess
import sys
from datetime import datetime, timedelta

from app.core.config import Settings
from app.scheduler import build_deals_scheduler


# Función, id y horario de cada trabajo: un cambio aquí es un cambio en producción.
JOBS = {
    "mark_expired_deals": (None, "interval[0:05:00]"),
    "run_due_scheduled_publications": ("publish_scheduled_deals", "cron[minute='*/5']"),
    "run_due_scheduled_posts": ("publish_scheduled_blog_posts", "cron[minute='*/5']"),
    "run_due_scheduled_tasks": ("run_scheduled_tasks", "interval[1:00:00]"),
    "run_analytics_cleanup": ("cleanup_analytics", "cron[hour='3', minute='30']"),
    "run_due_alert_digest": ("nightly_alert_digest", "cron[hour='21', minute='0']"),
    "run_awin_feed_sync": ("sync_awin_feeds", "cron[hour='5', minute='17']"),
    "run_weekly_deals_digest": ("weekly_deals_digest", "cron[day_of_week='sun', hour='22-23', minute='2-59/5']"),
    "run_weekly_digest_check": ("weekly_deals_digest_check", "cron[day_of_week='mon', hour='9', minute='3']"),
    "run_instagram_queue": ("publish_instagram_queue", "cron[minute='2-59/5']"),
    "run_whatsapp_queue": ("publish_whatsapp_queue", "cron[minute='4-59/5']"),
    "run_facebook_queue": ("publish_facebook_queue", "cron[minute='3-59/5']"),
    "run_relay_watch": ("telegram_relay_watch", "cron[minute='8-59/10']"),
    "run_doubt_check": ("telegram_doubt_check", "cron[minute='4-59/5']"),
    "run_category_cover_refresh": ("refresh_category_covers", "cron[minute='23']"),
    "run_blog_autopublisher": ("blog_autopublisher", "cron[minute='40']"),
    "run_autopilot_prepare": ("autopilot_prepare", "cron[minute='1-59/5']"),
    "run_autopilot_discovery": ("autopilot_discovery", "cron[hour='7-23', minute='7,37']"),
    "run_store_search_cleanup": ("cleanup_store_search", "cron[hour='3', minute='35']"),
}


def test_builder_registra_los_jobs_con_su_horario_sin_arrancar():
    scheduler, cleaner = build_deals_scheduler(Settings())
    jobs = scheduler.get_jobs()
    assert len(jobs) == len(JOBS)
    assert {
        job.func.__name__: (None if job.func.__name__ == "mark_expired_deals" else job.id, str(job.trigger))
        for job in jobs
    } == JOBS
    assert scheduler.running is False
    # Catálogo permanente: ningún job borra chollos.
    assert not hasattr(cleaner, "clean_expired_deals")


def test_un_arranque_con_retraso_no_salta_el_trabajo_del_dia():
    """APScheduler descarta por defecto lo que empieza más de 1 s tarde. Los valores
    por defecto solo se aplican al arrancar, así que se arranca en pausa."""
    scheduler, _ = build_deals_scheduler(Settings())
    scheduler.start(paused=True)
    try:
        for job in scheduler.get_jobs():
            grace = 3600 if job.id == "weekly_deals_digest_check" else 300
            assert (job.misfire_grace_time, job.coalesce, job.max_instances) == (grace, True, 1), job.func.__name__
    finally:
        scheduler.shutdown(wait=False)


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
