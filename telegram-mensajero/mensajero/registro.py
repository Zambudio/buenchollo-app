"""Lo que se ha enviado, en SQLite. De aquí depende que una clave no salga dos veces."""

import secrets
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

RESERVED, SENT, REJECTED, DOUBTFUL, CANCELLED = "reservado", "enviado", "rechazado", "dudoso", "anulado"
DAY = 24 * 3600

_SCHEMA = """
CREATE TABLE IF NOT EXISTS envios (
    clave TEXT PRIMARY KEY, estado TEXT NOT NULL, message_id INTEGER, random_id INTEGER, motivo TEXT, creado REAL NOT NULL
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS ajustes (nombre TEXT PRIMARY KEY, valor TEXT NOT NULL) WITHOUT ROWID;
"""


@dataclass(frozen=True)
class Entry:
    state: str
    message_id: int | None = None
    reason: str | None = None


class Ledger:
    def __init__(self, path: Path, now: Callable[[], float] = time.time) -> None:
        self._now = now
        # Nuevo en cada arranque y sin guardar: restaurar una copia exige arrancar otra
        # vez, así que un «anulado» de una base a la que le falten claves se nota.
        self.base = secrets.token_hex(8)
        self._db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        # Cada paso confirmado tiene que sobrevivir a un corte de luz. En este modo, FULL
        # no basta: no asegura en disco el borrado del diario, que es lo que confirma.
        self._db.execute("PRAGMA journal_mode = DELETE")
        self._db.execute("PRAGMA synchronous = EXTRA")
        self._db.executescript(_SCHEMA)
        self._db.execute("UPDATE envios SET estado = ?, motivo = 'reinicio' WHERE estado = ?", (DOUBTFUL, RESERVED))

    def close(self) -> None:
        self._db.close()

    def get(self, key: str) -> Entry | None:
        row = self._db.execute("SELECT estado, message_id, motivo FROM envios WHERE clave = ?", (key,)).fetchone()
        return Entry(*row) if row else None

    def reserve(self, key: str, random_id: int, expires: float) -> bool:
        """True solo para quien crea la reserva: es el único que puede enviar."""
        return self._create(key, RESERVED, random_id=random_id, expires=expires)

    def reject(self, key: str, reason: str) -> None:
        self._create(key, REJECTED, reason=reason)

    def cancel(self, key: str) -> Entry:
        self._create(key, CANCELLED)
        return self.get(key)

    def _create(
        self, key: str, state: str, *, random_id: int | None = None, reason: str | None = None,
        expires: float | None = None,
    ) -> bool:
        self._db.execute("BEGIN IMMEDIATE")
        try:
            now = self._now()
            if expires is not None and now >= expires:
                state, reason, random_id = REJECTED, "caducado", None
            created = self._db.execute(
                "INSERT INTO envios (clave, estado, random_id, motivo, creado) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT DO NOTHING", (key, state, random_id, reason, now),
            ).rowcount == 1
            self._db.execute("COMMIT")
        except BaseException:
            if self._db.in_transaction:
                self._db.execute("ROLLBACK")
            raise
        return created and state != REJECTED

    def finish(self, key: str, state: str, *, message_id: int | None = None, reason: str | None = None) -> None:
        self._db.execute(
            "UPDATE envios SET estado = ?, message_id = ?, motivo = ? WHERE clave = ? AND estado = ?",
            (state, message_id, reason, key, RESERVED),
        )

    def sent_today(self) -> int:
        return self._db.execute(
            "SELECT count(*) FROM envios WHERE estado IN (?, ?, ?) AND creado > ?",
            (RESERVED, SENT, DOUBTFUL, self._now() - DAY),
        ).fetchone()[0]

    def last_sent(self) -> float:
        return self._db.execute(
            "SELECT coalesce(max(creado), 0) FROM envios WHERE estado IN (?, ?, ?)", (RESERVED, SENT, DOUBTFUL)
        ).fetchone()[0]

    # ── Ajustes que tienen que sobrevivir a un reinicio ───────────────────────

    def setting(self, name: str) -> str | None:
        row = self._db.execute("SELECT valor FROM ajustes WHERE nombre = ?", (name,)).fetchone()
        return row[0] if row else None

    def set(self, name: str, value: object | None) -> None:
        if value is None:
            self._db.execute("DELETE FROM ajustes WHERE nombre = ?", (name,))
        else:
            self._db.execute("INSERT OR REPLACE INTO ajustes VALUES (?, ?)", (name, str(value)))
