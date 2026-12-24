"""Verifica que los modelos de scheduled_tasks resuelven sus relaciones
(FK a profiles) en un proceso aislado, igual que scheduled_deals
(test_scheduler_builder.py::test_repositorio_programado_resuelve_mappers_en_proceso_aislado)."""
import subprocess
import sys


def test_scheduled_tasks_resuelve_mappers_en_proceso_aislado():
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "from app.modules.scheduled_tasks.domain.models import ScheduledTask, ScheduledTaskRun, ScheduledTaskRunItem; "
                "from sqlalchemy import inspect; "
                "inspect(ScheduledTask); inspect(ScheduledTaskRun); inspect(ScheduledTaskRunItem)"
            ),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_tablenames():
    from app.modules.scheduled_tasks.domain.models import (
        ScheduledTask,
        ScheduledTaskRun,
        ScheduledTaskRunItem,
    )

    assert ScheduledTask.__tablename__ == "scheduled_tasks"
    assert ScheduledTaskRun.__tablename__ == "scheduled_task_runs"
    assert ScheduledTaskRunItem.__tablename__ == "scheduled_task_run_items"


def test_los_indices_de_las_migraciones_estan_en_los_modelos():
    """Si faltan aquí, `alembic revision --autogenerate` propondría borrarlos."""
    from app.modules.deals.domain.models import Deal
    from app.modules.scheduled_tasks.domain.models import ScheduledTaskRun, ScheduledTaskRunItem

    names = {index.name for model in (Deal, ScheduledTaskRun, ScheduledTaskRunItem) for index in model.__table__.indexes}
    assert names >= {
        "uq_deals_external_id",
        "ix_scheduled_task_runs_task_id_started_at",
        "ix_scheduled_task_run_items_run_id",
    }
