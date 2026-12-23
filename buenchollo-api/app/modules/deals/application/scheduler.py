"""Construcción del scheduler de mantenimiento de deals.

Extraído del lifespan de `main.py` (AUDIT_REPORT M-07) para que el mismo
conjunto de jobs pueda ejecutarse en el proceso web (modo actual, un solo
worker) o en un proceso dedicado (`python -m app.run_scheduler`) cuando
uvicorn pase a múltiples workers — sin duplicar jobs por worker.
"""

from apscheduler.schedulers.background import BackgroundScheduler

from app.core.config import Settings
from app.modules.deals.application.cleaner_service import DealCleanerService
from app.modules.scheduled_deals.application.publication_worker import run_due_scheduled_publications
from app.modules.blog.application.scheduler import run_due_scheduled_posts
from app.modules.telegram.application.doubts import run_doubt_check
from app.modules.telegram.application.relay_watch import run_relay_watch
from app.modules.scheduled_tasks.application.scheduler import run_due_scheduled_tasks
from app.modules.analytics.application.cleanup import run_analytics_cleanup
from app.modules.emails.application.digest_worker import run_due_alert_digest
from app.modules.affiliates.application.feed_sync_job import run_awin_feed_sync
from app.modules.telegram.application.weekly_digest import run_weekly_deals_digest
from app.modules.facebook.application.publisher import run_facebook_queue
from app.modules.instagram.application.publisher import run_instagram_queue
from app.modules.whatsapp.application.publisher import run_whatsapp_queue
from app.modules.categories.application.cover_job import run_category_cover_refresh
from app.modules.blog_autopublish.application.job import run_blog_autopublisher
from app.modules.deal_autopilot.application.discover import run_autopilot_discovery
from app.modules.deal_autopilot.application.prepare import run_autopilot_prepare

from app.modules.store_search.application.cleanup import run_store_search_cleanup

from app.core.jobs import SCHEDULER_TIMEZONE


def build_deals_scheduler(settings: Settings) -> tuple[BackgroundScheduler, DealCleanerService]:
    """Crea (sin arrancar) el scheduler con los jobs de mantenimiento.

    Devuelve también el cleaner (caducidad por fecha y activación de
    programados). Ningún job borra chollos: catálogo permanente.

    Nota: también registra la publicación programada de artículos del blog.
    El contenedor `buenchollo-scheduler` es el único proceso dedicado a jobs
    periódicos del monolito, así que se reutiliza en vez de crear un
    segundo contenedor/entrypoint solo para el blog.
    """
    scheduler = BackgroundScheduler(timezone=SCHEDULER_TIMEZONE)
    cleaner = DealCleanerService(settings)
    scheduler.add_job(cleaner.mark_expired_deals, "interval", minutes=5)
    scheduler.add_job(
        run_due_scheduled_publications,
        "cron",
        minute="*/5",
        args=[settings],
        id="publish_scheduled_deals",
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        run_due_scheduled_posts,
        "cron",
        minute="*/5",
        args=[settings],
        id="publish_scheduled_blog_posts",
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        run_due_scheduled_tasks,
        "interval",
        hours=1,
        args=[settings],
        id="run_scheduled_tasks",
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        run_analytics_cleanup,
        "cron",
        hour=3,
        minute=30,
        args=[settings],
        id="cleanup_analytics",
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        run_due_alert_digest,
        "cron",
        hour=21,
        minute=0,
        args=[settings],
        id="nightly_alert_digest",
        max_instances=1,
        coalesce=True,
    )
    # Feeds de producto Awin seleccionados: una vez al día (la lista de feeds
    # dice si cambió cada uno; sin credenciales de feeds el job no hace nada).
    scheduler.add_job(
        run_awin_feed_sync,
        "cron",
        hour=5,
        minute=17,
        args=[settings],
        id="sync_awin_feeds",
        max_instances=1,
        coalesce=True,
    )
    # «Los chollos de la semana» al canal Admin: domingos a las 22:30. Si el
    # contenedor estaba parado a esa hora, se envía al arrancar dentro de la
    # hora siguiente (misfire_grace_time); después ya no, para no mandar un
    # resumen de domingo el lunes.
    scheduler.add_job(
        run_weekly_deals_digest,
        "cron",
        day_of_week="sun",
        hour=22,
        minute=30,
        args=[settings],
        id="weekly_deals_digest",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=3600,
    )
    # Las colas de redes van cada 5 min y desfasadas 2-4 min respecto a las
    # programaciones (*/5), que son las que las llenan. Cada paso abre una conexión
    # a Supabase aunque no haya nada: con pasos de 1-2 min eran ~2.900 al día (ADR-028).
    # Cola de Instagram: publica en el feed lo que ha salido en el canal
    # principal de Telegram y renueva el token. Sin INSTAGRAM_ENABLED no hace nada.
    scheduler.add_job(
        run_instagram_queue,
        "cron",
        minute="2-59/5",
        args=[settings],
        id="publish_instagram_queue",
        max_instances=1,
        coalesce=True,
    )
    # Cola del Canal de WhatsApp: una publicación como mucho por paso, con
    # intervalo mínimo y tope diario (WHATSAPP_*). Sin WHATSAPP_ENABLED no hace nada.
    scheduler.add_job(
        run_whatsapp_queue,
        "cron",
        minute="4-59/5",
        args=[settings],
        id="publish_whatsapp_queue",
        max_instances=1,
        coalesce=True,
    )
    # Cola de la página de Facebook. Sin FACEBOOK_ENABLED no hace nada.
    scheduler.add_job(
        run_facebook_queue,
        "cron",
        minute="3-59/5",
        args=[settings],
        id="publish_facebook_queue",
        max_instances=1,
        coalesce=True,
    )
    # Aviso al dueño si se cierra la sesión del mensajero de Telegram. No usa la BD;
    # sin TELEGRAM_RELAY_ENABLED no hace nada.
    scheduler.add_job(
        run_relay_watch,
        "cron",
        minute="8-59/10",
        args=[settings],
        id="telegram_relay_watch",
        max_instances=1,
        coalesce=True,
    )
    # Publicaciones de Telegram que no se sabe si salieron: se resuelven o se avisa.
    scheduler.add_job(
        run_doubt_check,
        "cron",
        minute="4-59/5",
        args=[settings],
        id="telegram_doubt_check",
        max_instances=1,
        coalesce=True,
    )
    # Portadas de categorías: la foto del mejor chollo activo, y para las que
    # nunca tuvieron chollos, una imagen representativa de Amazon.
    scheduler.add_job(
        run_category_cover_refresh,
        "cron",
        minute=23,
        args=[settings],
        id="refresh_category_covers",
        max_instances=1,
        coalesce=True,
    )
    # Publicador automático del blog desde Drive: si hoy toca, programa el
    # artículo pendiente más antiguo para las 21:00. Sin BLOG_AUTOPUBLISH_ENABLED no hace nada.
    scheduler.add_job(
        run_blog_autopublisher,
        "cron",
        minute=40,
        args=[settings],
        id="blog_autopublisher",
        max_instances=1,
        coalesce=True,
    )
    # Publicación automática de chollos (ADR-029). Prepara la siguiente 4 min antes
    # de cada paso del worker de programaciones, que es quien la envía. Con el
    # interruptor apagado solo lee una fila.
    scheduler.add_job(
        run_autopilot_prepare,
        "cron",
        minute="1-59/5",
        args=[settings],
        id="autopilot_prepare",
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        run_autopilot_discovery,
        "cron",
        hour="7-23",
        minute="7,37",
        args=[settings],
        id="autopilot_discovery",
        max_instances=1,
        coalesce=True,
    )
    # Caché y clics antiguos del buscador en otras tiendas (ADR-032).
    scheduler.add_job(
        run_store_search_cleanup,
        "cron",
        hour=3,
        minute=35,
        args=[settings],
        id="cleanup_store_search",
        max_instances=1,
        coalesce=True,
    )
    return scheduler, cleaner
