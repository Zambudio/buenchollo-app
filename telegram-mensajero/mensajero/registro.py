"""Lo que se ha enviado, en SQLite. De aquí depende que una clave no salga dos veces."""

import secrets
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

# `preparando`: recibido y sin enviar. `dudoso` solo cambia si el mensaje se ve en el canal.
PREPARING, RESERVED, SENT, REJECTED = "preparando", "reservado", "enviado", "rechazado"
DOUBTFUL, CANCELLED = "dudoso", "anulado"
_MAYBE_SENT = (RESERVED, SENT, DOUBTFUL)
DAY = 24 * 3600

_SCHEMA = """
CREATE TABLE IF NOT EXISTS envios (
    clave TEXT PRIMARY KEY, estado TEXT NOT NULL, message_id INTEGER, motivo TEXT,
    creado REAL NOT NULL, intento REAL NOT NULL DEFAULT 0, texto TEXT
);
CREATE TABLE IF NOT EXISTS ajustes (nombre TEXT PRIMARY KEY, valor TEXT NOT NULL) WITHOUT ROWID;
"""


@dataclass(frozen=True)
class Entry:
    state: str
    message_id: int | None = None
    reason: str | None = None


@dataclass(frozen=True)
class Doubt:
    text: str
    created: float
    tried: float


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
        # Sin reservar no se había enviado nada: es seguro.
        self._move(None, (PREPARING,), REJECTED, reason="reinicio")
        self._move(None, (RESERVED,), DOUBTFUL, reason="reinicio")

    def close(self) -> None:
        self._db.close()

    def get(self, key: str) -> Entry | None:
        row = self._db.execute("SELECT estado, message_id, motivo FROM envios WHERE clave = ?", (key,)).fetchone()
        return Entry(*row) if row else None

    def accept(self, key: str, text: str) -> bool:
        """True si la clave es nueva. El texto se guarda por si hay que buscarlo en el canal."""
        return self._insert(key, PREPARING, text)

    def reserve(self, key: str, expires: float) -> bool:
        """True solo si seguía preparándose y no ha caducado: es el único que puede enviar."""
        if self._now() >= expires:
            self.reject(key, "caducado")
            return False
        return self._db.execute(
            "UPDATE envios SET estado = ?, intento = ? WHERE clave = ? AND estado = ?",
            (RESERVED, self._now(), key, PREPARING),
        ).rowcount == 1

    def reject(self, key: str, reason: str) -> None:
        self._move(key, (PREPARING,), REJECTED, reason=reason)

    def cancel(self, key: str) -> Entry:
        if not self._insert(key, CANCELLED):
            self._move(key, (PREPARING,), CANCELLED)
        return self.get(key)

    def finish(self, key: str, state: str, *, message_id: int | None = None, reason: str | None = None) -> None:
        self._move(key, (RESERVED,), state, message_id=message_id, reason=reason)

    def _insert(self, key: str, state: str, text: str | None = None) -> bool:
        return self._db.execute(
            "INSERT INTO envios (clave, estado, creado, texto) VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING",
            (key, state, self._now(), text),
        ).rowcount == 1

    def _move(
        self, key: str | None, before: tuple[str, ...], after: str, *, message_id: int | None = None,
        reason: str | None = None,
    ) -> None:
        """Cada cambio es una sola sentencia: o se da entero o no se da. `key` None: todas."""
        self._db.execute(
            "UPDATE envios SET estado = ?, message_id = ?, motivo = ?, texto = CASE WHEN ? THEN texto END "
            f"WHERE (? IS NULL OR clave = ?) AND estado IN ({', '.join('?' * len(before))})",
            (after, message_id, reason, after == DOUBTFUL, key, key, *before),
        )

    def doubt(self, key: str) -> Doubt | None:
        row = self._db.execute(
            "SELECT texto, creado, intento FROM envios WHERE clave = ? AND estado = ?", (key, DOUBTFUL)
        ).fetchone()
        return Doubt(*row) if row else None

    def found(self, key: str, message_id: int) -> None:
        self._move(key, (DOUBTFUL,), SENT, message_id=message_id)

    def message_ids(self) -> set[int]:
        rows = self._db.execute("SELECT message_id FROM envios WHERE message_id IS NOT NULL ORDER BY creado DESC LIMIT 200")
        return {row[0] for row in rows}

    def sent_today(self) -> int:
        return self._db.execute(
            "SELECT count(*) FROM envios WHERE estado IN (?, ?, ?) AND creado > ?", (*_MAYBE_SENT, self._now() - DAY),
        ).fetchone()[0]

    def last_sent(self) -> float:
        return self._db.execute(
            "SELECT coalesce(max(intento), 0) FROM envios WHERE estado IN (?, ?, ?)", _MAYBE_SENT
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
