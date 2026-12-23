"""Lo que se ha enviado, en SQLite. De aquí depende que una clave no salga dos veces."""

import secrets
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

# `preparando`: recibido y sin enviar. `perdido`: se envió con duda y se ha visto que no está
# en el canal ni va a salir. `dudoso` solo es final cuando ya no se guarda el post.
PREPARING, RESERVED, SENT, REJECTED = "preparando", "reservado", "enviado", "rechazado"
DOUBTFUL, CANCELLED, LOST = "dudoso", "anulado", "perdido"
_MAYBE_SENT = (RESERVED, SENT, DOUBTFUL)
DAY = 24 * 3600

_SCHEMA = """
CREATE TABLE IF NOT EXISTS envios (
    clave TEXT PRIMARY KEY, estado TEXT NOT NULL, message_id INTEGER, random_id INTEGER, motivo TEXT,
    creado REAL NOT NULL, intento REAL NOT NULL DEFAULT 0, repetido INTEGER NOT NULL DEFAULT 0, post BLOB
);
CREATE TABLE IF NOT EXISTS ajustes (nombre TEXT PRIMARY KEY, valor TEXT NOT NULL) WITHOUT ROWID;
"""


@dataclass(frozen=True)
class Entry:
    state: str
    message_id: int | None = None
    reason: str | None = None
    # False: se sigue comprobando si salió.
    final: bool = True


@dataclass(frozen=True)
class Doubt:
    key: str
    post: bytes
    random_id: int
    created: float
    tried: float
    repeated: bool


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
        row = self._db.execute(
            "SELECT estado, message_id, motivo, estado NOT IN (?, ?) AND post IS NULL FROM envios WHERE clave = ?",
            (PREPARING, RESERVED, key),
        ).fetchone()
        return Entry(*row[:3], final=bool(row[3])) if row else None

    def accept(self, key: str, post: bytes) -> bool:
        """True si la clave es nueva. El post se guarda hasta saber si ha salido."""
        return self._insert(key, PREPARING, post)

    def reserve(self, key: str, random_id: int, expires: float) -> bool:
        """True solo si seguía preparándose y no ha caducado: es el único que puede enviar."""
        if self._now() >= expires:
            self.reject(key, "caducado")
            return False
        return self._db.execute(
            "UPDATE envios SET estado = ?, random_id = ?, intento = ? WHERE clave = ? AND estado = ?",
            (RESERVED, random_id, self._now(), key, PREPARING),
        ).rowcount == 1

    def reject(self, key: str, reason: str) -> None:
        self._move(key, (PREPARING,), REJECTED, reason=reason)

    def cancel(self, key: str) -> Entry:
        if not self._insert(key, CANCELLED):
            self._move(key, (PREPARING,), CANCELLED)
        return self.get(key)

    def finish(self, key: str, state: str, *, message_id: int | None = None, reason: str | None = None) -> None:
        self._move(key, (RESERVED,), state, message_id=message_id, reason=reason)

    def _insert(self, key: str, state: str, post: bytes | None = None) -> bool:
        return self._db.execute(
            "INSERT INTO envios (clave, estado, creado, post) VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING",
            (key, state, self._now(), post),
        ).rowcount == 1

    def _move(
        self, key: str | None, before: tuple[str, ...], after: str, *, message_id: int | None = None,
        reason: str | None = None,
    ) -> None:
        """Cada cambio es una sola sentencia: o se da entero o no se da. `key` None: todas."""
        self._db.execute(
            "UPDATE envios SET estado = ?, message_id = ?, motivo = ?, post = CASE WHEN ? THEN post END "
            f"WHERE (? IS NULL OR clave = ?) AND estado IN ({', '.join('?' * len(before))})",
            (after, message_id, reason, after == DOUBTFUL, key, key, *before),
        )

    # ── Envíos dudosos ────────────────────────────────────────────────────────

    def doubts(self) -> list[Doubt]:
        rows = self._db.execute(
            "SELECT clave, post, random_id, creado, intento, repetido FROM envios "
            "WHERE estado = ? AND post IS NOT NULL ORDER BY creado", (DOUBTFUL,),
        )
        return [Doubt(*row[:5], repeated=bool(row[5])) for row in rows]

    def repeat(self, key: str, *, created_after: float) -> bool:
        """Se apunta antes de repetir: solo puede pasar una vez, y no si ya es tarde."""
        return self._db.execute(
            "UPDATE envios SET repetido = 1, intento = ? WHERE clave = ? AND repetido = 0 AND creado > ?",
            (self._now(), key, created_after),
        ).rowcount == 1

    def settle(self, key: str, state: str, *, message_id: int | None = None, reason: str | None = None) -> None:
        self._move(key, (DOUBTFUL,), state, message_id=message_id, reason=reason)

    def give_up(self, key: str) -> None:
        """No se ha podido saber: queda dudoso para siempre."""
        self._db.execute("UPDATE envios SET post = NULL WHERE clave = ? AND estado = ?", (key, DOUBTFUL))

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
