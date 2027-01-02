"""Puertos del publicador: origen de artículos, Amazon, quitafondos, Storage, portadas e IA."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from app.modules.blog_autopublish.infrastructure.cover_job import CoverJob


@dataclass(frozen=True)
class FolderRef:
    id: str
    name: str
    created_time: datetime


@dataclass(frozen=True)
class FileRef:
    id: str
    name: str
    mime_type: str


class ArticleSource(Protocol):
    """Carpetas de «Sin publicar» (Google Drive o una carpeta local). Lanza
    `SourceUnavailableError` si el origen no funciona; otro error es de ese archivo."""

    def list_pending_folders(self) -> list[FolderRef]: ...

    def list_files(self, folder_id: str) -> list[FileRef]: ...

    def download(self, file_id: str) -> bytes: ...

    def move_to_published(self, folder_id: str) -> None: ...


@dataclass(frozen=True)
class AmazonCandidate:
    asin: str
    title: str
    image_url: str | None
    # Categorías reales de Amazon (ids), sin las promocionales.
    categories: frozenset[str] = frozenset()


@dataclass(frozen=True)
class ProductFacts:
    """Ficha de Amazon de un posible sustituto: lo único que la IA puede usar
    para escribir sobre él."""

    asin: str
    title: str
    brand: str
    features: tuple[str, ...]
    image_url: str | None
    in_stock: bool
    # El que da Amazon: a veces el comercial («OMEN 27q G3») y a veces una
    # referencia de catálogo («90LM0C80-B01171»).
    model: str = ""


class ProductCatalog(Protocol):
    """Cualquier método lanza `CatalogUnavailableError` si Amazon no funciona."""

    def check(self) -> None:
        """Una búsqueda de prueba."""
        ...

    def search(self, keywords: str) -> list[AmazonCandidate]: ...

    def facts(self, asins: list[str]) -> list[ProductFacts]: ...

    def in_stock(self, asins: list[str]) -> dict[str, bool]: ...

    def download_image(self, url: str) -> bytes | None: ...

    def affiliate_url(self, asin: str) -> str: ...


class BackgroundRemover(Protocol):
    def mask(self, image: bytes, model: str) -> bytes:
        """PNG en grises del tamaño de la foto: blanco el producto, negro el fondo.
        Lanza `CutoutUnavailableError` si no se pudo calcular."""
        ...


class ImageStore(Protocol):
    def upload(self, path: str, data: bytes, content_type: str) -> str:
        """Sube y devuelve la URL pública. `path` es único para ese contenido: si ya
        existe, es que se subió antes. Lanza `StorageUnavailableError` si no se pudo."""
        ...


@dataclass(frozen=True)
class CoverBrief:
    """Lo que hace falta para ilustrar la portada de un artículo."""

    title: str
    slug: str
    context: str
    photos: tuple[bytes, ...] = ()  # fotos de sus productos, para dibujarlos reconocibles
    recent_alts: tuple[str, ...] = ()  # portadas que salen al lado: para no repetirse
    recent_kinds: tuple[str, ...] = ()


@dataclass(frozen=True)
class GeneratedCover:
    kind: str  # `cover_style.KINDS`
    image: bytes  # WebP a 16:9, tal como se publica
    alt: str


@dataclass(frozen=True)
class CoverSet:
    best: GeneratedCover
    others: tuple[GeneratedCover, ...]
    rejected: Mapping[str, str] = field(default_factory=dict)  # variante → por qué no se debe publicar


class CoverGenerationError(Exception):
    """No se pudo generar la portada; el mensaje es el motivo, sin secretos."""


class ServiceUnavailableError(Exception):
    """Falta algo que necesitan todos los artículos: se para la pasada en vez de
    dejarlos en borrador. El mensaje es el motivo, sin secretos."""

    what: str  # cómo se llama en el aviso


class CutoutUnavailableError(ServiceUnavailableError):
    """El quitafondos no funciona para ninguna foto (caído, sin memoria, lento)."""

    what = "el quitafondos"


class CatalogUnavailableError(ServiceUnavailableError):
    """Amazon no responde o rechaza la cuenta; no dice nada de si el producto existe."""

    what = "Amazon"


class SourceUnavailableError(ServiceUnavailableError):
    """Google Drive no responde o ha retirado el permiso."""

    what = "Google Drive"


class StorageUnavailableError(ServiceUnavailableError):
    """No se pueden subir imágenes."""

    what = "Supabase Storage"


class AIUnavailableError(ServiceUnavailableError):
    """La IA no funciona para ningún artículo (modelo retirado, clave, cuota,
    servicio caído); el mensaje es el motivo, sin secretos. No dice nada del
    artículo: se para la pasada en vez de dejarlo en borrador."""

    what = "la IA"


class CoverGenerator(Protocol):
    """Portada ilustrada con IA en tres variantes."""

    def generate(self, brief: CoverBrief, job: CoverJob) -> CoverSet:
        """Sigue por donde iba `job`, donde guarda cada cosa al pagarla. Lanza `CoverGenerationError` si no salió ninguna publicable y
        `AIUnavailableError` si la IA está caída."""
        ...


class EditorialAssistant(Protocol):
    """Decisiones con IA (modelo barato). `None` = no hay respuesta fiable; si
    la IA está caída, cualquier método lanza `AIUnavailableError`."""

    def choose_product(self, name: str, context: str, candidates: list[AmazonCandidate]) -> int | None: ...

    def product_reason(self, name: str, analysis: str, taken: list[str] | None = None) -> str | None: ...

    def choose_category(self, wanted: str, title: str, options: list[str]) -> int | None: ...

    def substitute_query(self, article_title: str, section: str) -> str | None: ...

    def choose_substitute(self, article_title: str, section: str, candidates: list[ProductFacts]) -> int | None: ...

    def write_section(self, article_title: str, section: str, product: ProductFacts) -> dict | None:
        """{"name", "reason", "paragraphs", "pros", "cons"} en Markdown."""
        ...

    def check_claims(self, product: ProductFacts, claims: list[str]) -> list[bool] | None:
        """Para cada afirmación, si consta en la ficha; `None` si no hay veredicto."""
        ...

    def rewrite_fragments(self, fragments: list[str], instruction: str) -> list[str] | None: ...
