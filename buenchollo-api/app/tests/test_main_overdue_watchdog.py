"""La API arranca el vigilante de programaciones atrasadas y lo para al cerrar."""
import asyncio
from unittest.mock import patch

from fastapi.testclient import TestClient

import app.main as main


def test_lifespan_arranca_y_cancela_el_vigilante():
    started = {}

    def _start(settings, session_factory):
        started["factory"] = session_factory
        started["task"] = asyncio.get_running_loop().create_task(asyncio.sleep(3600))
        return started["task"]

    with patch.object(main, "start_overdue_watchdog", side_effect=_start), \
         patch.object(main.settings, "scheduler_enabled", False):
        with TestClient(main.app):
            assert not started["task"].done()

    assert started["factory"] is main.AsyncSessionLocal
    assert started["task"].cancelled()
