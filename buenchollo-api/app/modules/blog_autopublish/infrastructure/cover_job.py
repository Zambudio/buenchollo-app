"""Carpeta de trabajo de las portadas de un artículo: guarda cada cosa en cuanto se paga
para que un corte, un fallo de Storage o de la base de datos no la vuelvan a cobrar, y
cuenta los intentos para que sumen entre pasadas."""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from PIL import Image

from app.modules.blog_autopublish.domain.cover_style import KINDS
from app.modules.blog_autopublish.domain.ports import GeneratedCover, ServiceUnavailableError

# Imágenes que se piden como mucho por variante, en total: seis por artículo.
MAX_PAINTS = 2
# Respuestas de la IA de texto que no sirven, en total, por paso (escenas y revisión).
MAX_BAD_ANSWERS = 2
_STATE = "estado.json"
_LOCK = ".lock"


class CoverWorkspaceError(ServiceUnavailableError):
    """No se puede guardar lo que se paga (o lo está usando otro proceso): no se gasta nada."""

    what = "el disco de las portadas"


def safe_name(text: str) -> str:
    """Nombre de carpeta que no puede salirse de la suya: el texto, o su hash si lleva algo raro."""
    return text if re.fullmatch(r"[A-Za-z0-9_-]{1,128}", text) else hashlib.sha256(text.encode()).hexdigest()[:32]


@contextmanager
def exclusive(directory: Path) -> Iterator[None]:
    """Un solo proceso a la vez en esa carpeta. El bloqueo es del sistema operativo: se
    suelta solo si el proceso muere."""
    try:
        file = (directory / _LOCK).open("a+b")
    except OSError as exc:
        raise CoverWorkspaceError(f"no se puede usar {directory} ({type(exc).__name__})") from exc
    with file:
        try:
            if os.name == "nt":
                import msvcrt

                file.seek(0)
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise CoverWorkspaceError(f"otro proceso está usando {directory}") from exc
        yield


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _readable(data: bytes) -> bool:
    try:
        with Image.open(io.BytesIO(data)) as picture:
            picture.load()
    except Exception:  # Pillow lanza de todo con un archivo dañado
        return False
    return True


class CoverJob:
    """Sin carpeta, solo en memoria."""

    def __init__(self, directory: Path | None = None) -> None:
        self._directory = directory
        self._mutex = threading.Lock()  # las variantes se pintan a la vez
        state = {}
        if directory and (directory / _STATE).exists():
            state = json.loads((directory / _STATE).read_text(encoding="utf-8"))
        self.paints: dict[str, int] = state.get("paints", {})
        self.style: str | None = state.get("style")  # con el que se hizo lo guardado
        self.scenes: dict[str, list[str]] = state.get("scenes", {})  # escena y alt, pendientes de pintar
        self.bad_scenes: int = state.get("bad_scenes", 0)
        self.bad_reviews: int = state.get("bad_reviews", 0)
        self.best: str | None = state.get("best")
        self.rejected: dict[str, str] = state.get("rejected", {})  # de las actuales, por variante
        self.discarded: list[dict[str, str]] = state.get("discarded", [])  # kind, alt, reason y file
        self.reasons: list[str] = state.get("reasons", [])
        self.painting: list[str] = state.get("painting", [])  # pedidas y sin confirmar
        self.covers: dict[str, GeneratedCover] = {}
        for kind, saved in state.get("covers", {}).items():
            file = directory / f"{kind}.webp"
            image = file.read_bytes() if file.exists() else b""
            if _digest(image) == saved["sha256"]:  # si no, está a medias o no es la que se revisó
                self.covers[kind] = GeneratedCover(kind, image, saved["alt"])
        for kind in list(self.painting):
            # Se cortó entre guardar la imagen y apuntarla: `spend` borró la que hubiera, así
            # que es la de ese intento.
            file = directory / f"{kind}.webp"
            if kind in self.scenes and file.exists() and _readable(image := file.read_bytes()):
                self._confirm(GeneratedCover(kind, image, self.scenes[kind][1]))
        if self.best not in self.covers:
            self.best = None

    def use_style(self, style: str) -> None:
        """Lo hecho con otro estilo se aparta y no se publica. Los intentos gastados siguen contando,
        repartidos entre las variantes de ahora: las de antes podían llamarse de otra forma."""
        if self.style == style:
            return
        if self.covers or self.scenes:
            self.reasons.append("lo guardado era de otro estilo de portada")
        self.rejected = {kind: "de otro estilo de portada" for kind in self.covers}
        each, extra = divmod(sum(self.paints.values()), len(KINDS))
        self.paints = {kind: each + (index < extra) for index, kind in enumerate(KINDS)}
        self.style, self.best, self.scenes, self.painting = style, None, {}, []
        self.discard_all()

    def spent(self) -> int:
        """Lo que se ha avanzado hacia los topes."""
        return sum(self.paints.values()) + self.bad_scenes

    def missing(self) -> tuple[str, ...]:
        """Variantes que faltan y aún se pueden pedir."""
        if max(self.bad_scenes, self.bad_reviews) >= MAX_BAD_ANSWERS:  # sin escena o sin revisión, no sirve pintar
            return ()
        return tuple(kind for kind in KINDS if kind not in self.covers and self.paints.get(kind, 0) < MAX_PAINTS)

    def needs_review(self) -> bool:
        return bool(self.covers) and self.best is None and self.bad_reviews < MAX_BAD_ANSWERS

    def spend(self, kind: str, amount: int = 1) -> None:
        """Se apunta antes de pedir la imagen: si el proceso muere, cuenta como gastada."""
        with self._mutex:
            if kind in self.painting:
                self.painting.remove(kind)
            if amount > 0:
                self._remove(f"{kind}.webp")
                self.painting.append(kind)
            self.paints[kind] = self.paints.get(kind, 0) + amount
            self._save()

    def refund(self, kind: str) -> None:
        """OpenAI contestó que no la hizo, o no llegó a recibir la petición."""
        self.spend(kind, -1)

    def add(self, cover: GeneratedCover) -> None:
        with self._mutex:
            if self._directory:
                self._write(f"{cover.kind}.webp", cover.image)
            self._confirm(cover)
            self._save()

    def _confirm(self, cover: GeneratedCover) -> None:
        found = {**self.covers, cover.kind: cover}
        # Terminan en cualquier orden. Las de otro estilo, al final: hay que apartarlas, no perderlas.
        self.covers = {kind: found[kind] for kind in (*KINDS, *found) if kind in found}
        self.scenes.pop(cover.kind, None)
        if cover.kind in self.painting:
            self.painting.remove(cover.kind)

    def discard_all(self) -> None:
        """Ninguna vale: se apartan, con su motivo, para pedir otras."""
        for kind, cover in self.covers.items():
            name = f"{kind}-descartada-{len(self.discarded) + 1}.webp"
            if self._directory:
                self._write(name, cover.image)
            self.discarded.append({"kind": kind, "alt": cover.alt, "reason": self.rejected.get(kind, ""), "file": name})
        self.covers, self.rejected = {}, {}
        self.save()

    def allow_retry(self) -> None:
        """Una persona ha decidido intentarlo otra vez: vuelve a haber intentos."""
        self.paints, self.bad_scenes, self.bad_reviews, self.reasons = {}, 0, 0, []
        self.save()

    def save(self) -> None:
        with self._mutex:
            self._save()

    def _save(self) -> None:
        if not self._directory:
            return
        state = {
            "style": self.style, "paints": self.paints, "scenes": self.scenes,
            "bad_scenes": self.bad_scenes, "bad_reviews": self.bad_reviews, "best": self.best, "rejected": self.rejected,
            "discarded": self.discarded, "reasons": self.reasons, "painting": self.painting,
            "covers": {
                kind: {"alt": cover.alt, "sha256": _digest(cover.image)} for kind, cover in self.covers.items()
            },
        }
        self._write(_STATE, json.dumps(state, ensure_ascii=False, indent=2).encode())

    def _remove(self, name: str) -> None:
        if not self._directory:
            return
        try:
            (self._directory / name).unlink(missing_ok=True)
        except OSError as exc:
            raise CoverWorkspaceError(f"no se puede escribir en {self._directory} ({type(exc).__name__})") from exc

    def _write(self, name: str, data: bytes) -> None:
        """Entero o nada."""
        path = self._directory / name
        partial = path.with_name(name + ".partial")
        try:
            with partial.open("wb") as file:
                file.write(data)
                file.flush()
                os.fsync(file.fileno())
            os.replace(partial, path)
        except OSError as exc:
            raise CoverWorkspaceError(f"no se puede escribir en {self._directory} ({type(exc).__name__})") from exc


@contextmanager
def open_cover_job(root: Path | None, folder_id: str, slug: str) -> Iterator[CoverJob]:
    """El trabajo de una carpeta de Drive. Falla antes de gastar si no se puede escribir."""
    if root is None:
        yield CoverJob()
        return
    directory = root / safe_name(folder_id) / safe_name(slug)
    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise CoverWorkspaceError(f"no se puede crear {directory} ({type(exc).__name__})") from exc
    with exclusive(directory):
        job = CoverJob(directory)
        job.save()
        yield job


def allow_retry(root: Path, folder_id: str) -> None:
    for state in (root / safe_name(folder_id)).glob(f"*/{_STATE}"):
        with exclusive(state.parent):
            CoverJob(state.parent).allow_retry()
