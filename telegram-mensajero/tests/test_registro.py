import shutil
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from mensajero.registro import CANCELLED, DOUBTFUL, REJECTED, RESERVED, SENT, Entry, Ledger

FOREVER = 9e12


@pytest.fixture
def path(tmp_path):
    return tmp_path / "registro.db"


@pytest.fixture
def ledger(path):
    ledger = Ledger(path)
    yield ledger
    ledger.close()


def test_every_step_survives_a_power_cut(ledger):
    assert ledger._db.execute("PRAGMA synchronous").fetchone()[0] == 3  # EXTRA: FULL y el directorio
    assert ledger._db.execute("PRAGMA journal_mode").fetchone()[0] == "delete"


def test_only_the_first_reservation_can_send(ledger):
    assert ledger.reserve("a", 1, FOREVER)
    assert not ledger.reserve("a", 2, FOREVER)
    ledger.finish("a", SENT, message_id=7)
    assert not ledger.reserve("a", 3, FOREVER)
    assert ledger.get("a") == Entry(SENT, 7, None)


def test_a_final_state_never_changes(ledger):
    ledger.reserve("a", 1, FOREVER)
    ledger.finish("a", DOUBTFUL, reason="corte")
    ledger.finish("a", REJECTED)
    ledger.reject("a", "otro")
    assert ledger.cancel("a") == Entry(DOUBTFUL, None, "corte")


def test_cancel_wins_over_a_late_reservation(ledger):
    assert ledger.cancel("a").state == CANCELLED
    assert not ledger.reserve("a", 1, FOREVER)
    assert ledger.get("a").state == CANCELLED


def test_cancel_does_not_touch_a_reservation(ledger):
    ledger.reserve("a", 1, FOREVER)
    assert ledger.cancel("a").state == RESERVED


def test_expired_is_never_reserved(path):
    ledger = Ledger(path, now=lambda: 100.0)
    assert not ledger.reserve("a", 1, expires=100.0)
    assert ledger.get("a") == Entry(REJECTED, None, "caducado")
    ledger.close()


def test_reserve_and_cancel_racing_leave_one_winner(path):
    first, second = Ledger(path), Ledger(path)
    with ThreadPoolExecutor(2) as pool:
        for n in range(60):
            reserved = pool.submit(first.reserve, f"k{n}", 1, FOREVER)
            cancelled = pool.submit(second.cancel, f"k{n}")
            assert reserved.result() == (cancelled.result().state == RESERVED)
    first.close(), second.close()


def test_a_restart_turns_a_pending_send_into_doubtful(path):
    ledger = Ledger(path)
    ledger.reserve("a", 1, FOREVER)
    ledger.close()
    again = Ledger(path)
    assert again.get("a").state == DOUBTFUL
    again.close()


def test_a_restored_copy_does_not_pass_for_the_same_database(path, tmp_path):
    ledger = Ledger(path)
    ledger.close()
    shutil.copy(path, tmp_path / "copia.db")
    ledger = Ledger(path)
    seen = ledger.base
    ledger.reserve("a", 1, FOREVER)
    ledger.close()
    shutil.copy(tmp_path / "copia.db", path)
    restored = Ledger(path)
    # A la copia le falta la clave: su «anulado» solo se distingue por el identificador.
    assert restored.cancel("a").state == CANCELLED
    assert restored.base != seen
    restored.close()


def test_a_failed_write_leaves_no_open_transaction(ledger):
    with pytest.raises(sqlite3.Error):
        ledger._create("a", None)
    assert ledger.reserve("b", 1, FOREVER)


def test_counts_only_what_may_have_been_sent(path):
    clock = [1000.0]
    ledger = Ledger(path, now=lambda: clock[0])
    ledger.reserve("a", 1, FOREVER)
    ledger.reject("b", "x")
    ledger.cancel("c")
    assert ledger.sent_today() == 1 and ledger.last_sent() == 1000.0
    clock[0] += 24 * 3600
    assert ledger.sent_today() == 0
    ledger.close()
