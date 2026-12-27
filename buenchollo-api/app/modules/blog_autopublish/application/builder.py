"""Monta un artículo a partir de una carpeta de Drive: lee el Markdown, busca
cada producto en Amazon, le quita el fondo a su foto, elige la portada (o la
genera con IA si la carpeta no trae ninguna foto) y
devuelve los campos del post más la lista de lo que falta.

No escribe en la base de datos: eso lo hace `AutopublishService`.
"""

from __future__ import annotations

import io
import re
import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field, replace

from PIL import Image

from app.modules.blog.domain.utils import slugify
from app.modules.blog_autopublish.domain.article import (
    Article,
    Paragraph,
    ProductSection,
    normalize_key,
    parse_article,
    parse_inline,
    plain,
    tidy_reason,
)
from app.modules.blog_autopublish.domain.editor_doc import ProductAssets, build_document
from app.modules.blog_autopublish.domain.grounding import (
    ground_section,
    grounded_text,
    keep_supported,
    section_claims,
)
from app.modules.blog_autopublish.domain.matching import (
    article_topic,
    best_candidates,
    complete_model,
    exact_name_match,
    is_bundle_or_accessory,
    match_category,
    names_only_known_codes,
    use_full_name,
)
from app.modules.blog_autopublish.domain.product_type import ProductType, infer_type
from app.modules.blog_autopublish.domain.pruning import (
    MIN_PRODUCTS,
    Slot,
    apply_rewrites,
    drop_tables_mentioning,
    fragments_to_rewrite,
    prune,
    section_markdown,
    short_name,
    swap_tag,
)
from app.modules.blog_autopublish.domain.ports import (
    ArticleSource,
    NO_PHOTO,
    BackgroundRemover,
    CoverGenerationError,
    CoverGenerator,
    CutoutUnavailableError,
    EditorialAssistant,
    FileRef,
    FolderRef,
    ImageStore,
    ProductCatalog,
    ServiceUnavailableError,
)
from app.modules.blog_autopublish.infrastructure.image_tools import is_readable, product_canvas, to_cover_webp

logger = logging.getLogger(__name__)

SUBSTITUTE_ATTEMPTS = 2
# Solo fotos: las SVG son ilustraciones y nunca se usan de portada.
_COVER_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp")
# Límites de los campos del post (BlogPostCreate).
_LIMITS = {"title": 180, "excerpt": 500, "seo_title": 200, "seo_description": 320, "cover_image_alt": 300}


@dataclass(frozen=True)
class Category:
    id: str
    name: str


@dataclass
class ProductReport:
    name: str
    asin: str | None = None
    amazon_title: str | None = None
    image_url: str | None = None
    affiliate_url: str | None = None
    problem: str | None = None
    # No está en Amazon.es (o no hay coincidencia clara): se busca sustituto.
    unavailable: bool = False


@dataclass
class BuiltArticle:
    folder: FolderRef
    fields: dict
    products: list[ProductReport] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        return not self.missing


class ArticleBuildError(Exception):
    """La carpeta no tiene un artículo legible."""


_TRAILING_BRAND = re.compile(r"\s*[|–—-]\s*BuenChollo(?:\s*Tech)?\s*$", re.I)


def clean_seo_title(title: str) -> str:
    """Sin la marca al final: la web añade « | BuenChollo Tech» a cada título."""
    return _TRAILING_BRAND.sub("", title.strip())


def pick_markdown(files: list[FileRef]) -> FileRef | None:
    markdowns = [f for f in files if f.name.lower().endswith(".md") and not normalize_key(f.name).startswith("notas")]
    if not markdowns:
        return None
    preferred = [f for f in markdowns if f.name.lower() == "articulo.md" or f.name.startswith("[ChatGPT]")]
    return (preferred or markdowns)[0]


def cover_files(files: list[FileRef]) -> list[FileRef]:
    return sorted(
        (f for f in files if "portada" in f.name.lower() and f.name.lower().endswith(_COVER_EXTENSIONS)),
        key=lambda f: f.name.lower(),
    )


class ArticleBuilder:
    def __init__(
        self,
        source: ArticleSource,
        catalog: ProductCatalog,
        remover: BackgroundRemover,
        store: ImageStore,
        assistant: EditorialAssistant | None,
        covers: CoverGenerator | None = None,
    ) -> None:
        self._source = source
        self._catalog = catalog
        self._remover = remover
        self._store = store
        self._assistant = assistant
        self._covers = covers
        self._reasons: list[str] = []

    def read_article(self, folder: FolderRef) -> tuple[Article, list[FileRef]]:
        files = self._source.list_files(folder.id)
        markdown = pick_markdown(files)
        if markdown is None:
            raise ArticleBuildError("La carpeta no tiene el Markdown del artículo")
        text = self._source.download(markdown.id).decode("utf-8", errors="replace")
        return parse_article(text), files

    def build(self, folder: FolderRef, categories: list[Category]) -> BuiltArticle:
        article, files = self.read_article(folder)
        self._catalog.check()  # como el quitafondos: se sabe antes de gastar nada
        self._check_cutouts()
        self._reasons = [p.reason for p in article.products if p.reason]
        slug = slugify(article.meta.slug or article.title)
        built = BuiltArticle(folder=folder, fields={})
        meta = article.meta

        category_id = self._category(article, categories, built)
        cover_url, generated_alt = self._cover(article, files, slug, built)
        article, assets = self._resolve_products(article, slug, built)
        meta = article.meta
        if not article.products:
            built.missing.append("El artículo no tiene productos con «Ventajas»")

        built.fields = {
            "title": article.title[: _LIMITS["title"]],
            "slug": slug,
            "excerpt": (meta.excerpt or "")[: _LIMITS["excerpt"]] or None,
            "content": build_document(article, assets),
            "cover_image_url": cover_url,
            "cover_image_alt": (generated_alt or meta.cover_alt or "")[: _LIMITS["cover_image_alt"]] or None,
            "category_id": category_id,
            "tags": meta.tags,
            "seo_title": clean_seo_title(meta.seo_title or "")[: _LIMITS["seo_title"]] or None,
            "seo_description": (meta.seo_description or "")[: _LIMITS["seo_description"]] or None,
            "canonical_url": None,
            "og_image_url": None,
            "is_featured": False,  # el carrusel del blog se elige a mano, diga lo que diga la ficha
        }
        for key, label in (
            ("excerpt", "extracto"),
            ("cover_image_alt", "alt de portada"),
            ("seo_title", "título SEO"),
            ("seo_description", "descripción SEO"),
        ):
            if not built.fields[key]:
                built.missing.append(f"Falta el {label} en la ficha del Markdown")
        if not meta.tags:
            built.notes.append("El Markdown no trae tags")
        return built

    def _check_cutouts(self) -> None:
        """Una máscara de prueba con cada modelo antes de empezar: si el quitafondos
        no funciona, se sabe sin haber gastado IA ni subido imágenes."""
        try:
            from app.modules.blog_autopublish.infrastructure.cutout import MAIN_MODEL, SECOND_MODEL
        except ImportError as exc:
            raise CutoutUnavailableError(f"falta «{exc.name}»: hay que reconstruir la imagen Docker") from exc
        sample = io.BytesIO()
        Image.linear_gradient("L").save(sample, format="PNG")
        for model in (MAIN_MODEL, SECOND_MODEL):
            self._remover.mask(sample.getvalue(), model)

    # ── piezas ───────────────────────────────────────────────────────────────

    def _category(self, article: Article, categories: list[Category], built: BuiltArticle) -> str | None:
        names = [c.name for c in categories]
        index = match_category(article.meta.category, names)
        if index is None and article.meta.category and self._assistant and names:
            index = self._assistant.choose_category(article.meta.category, article.title, names)
            if index is not None:
                built.notes.append(
                    f"Categoría «{article.meta.category}» no existe: elegida «{names[index]}» con IA"
                )
        if index is None:
            built.missing.append(f"Categoría «{article.meta.category or '—'}» sin equivalente en el blog")
            return None
        return categories[index].id

    def _cover(self, article: Article, files: list[FileRef], slug: str, built: BuiltArticle) -> tuple[str | None, str | None]:
        """URL de la portada y, si se generó, su alt. Solo fotos: sin ninguna en
        la carpeta (o si la IA ve que todas son ilustraciones) se genera una;
        si eso falla, no hay portada y el artículo se queda en borrador."""
        candidates, images, damaged = [], [], []
        for candidate in cover_files(files):
            image = self._source.download(candidate.id)
            if is_readable(image):
                candidates.append(candidate)
                images.append(image)
            else:
                damaged.append(candidate.name)
        if damaged and not images:
            raise ArticleBuildError(f"No se puede abrir ninguna foto de portada: {', '.join(damaged)}")
        if damaged:
            built.notes.append(f"Portadas descartadas porque no se pueden abrir: {', '.join(damaged)}")
        index = None
        if images and self._assistant:
            index = self._assistant.choose_cover(article.title, images)
        if index == NO_PHOTO:
            built.notes.append("Las portadas de la carpeta son ilustraciones: se descartan")
        elif images:
            if index is None:
                index = self._fallback_cover(article, candidates)
                if len(images) > 1:
                    built.notes.append("Portada elegida sin IA (la del Open Graph o la primera)")
            else:
                built.notes.append(f"Portada elegida con IA: {candidates[index].name}")
            return self._upload_cover(slug, images[index]), None

        if self._covers is None:
            built.missing.append("La carpeta no trae ninguna foto de portada y no hay generador (falta OPENAI_API_KEY)")
            return None, None
        try:
            generated = self._covers.generate(article.title, self._cover_context(article))
        except CoverGenerationError as exc:
            built.missing.append(f"La carpeta no trae ninguna foto de portada y no se pudo generar una: {exc}")
            return None, None
        built.notes.append("Portada generada con IA (la carpeta no traía ninguna foto)")
        return self._upload_cover(slug, generated.image), generated.alt

    def _upload_cover(self, slug: str, image: bytes) -> str:
        path = f"autopublish/{slug}/portada-{uuid.uuid4().hex[:10]}.webp"
        return self._store.upload(path, to_cover_webp(image), "image/webp")

    @staticmethod
    def _cover_context(article: Article) -> str:
        products = ", ".join(p.name for p in article.products)
        return f"{article.meta.excerpt or ''}\nProductos que compara: {products}".strip()

    @staticmethod
    def _fallback_cover(article: Article, candidates: list[FileRef]) -> int:
        og = normalize_key(article.meta.og_image or "")
        for index, candidate in enumerate(candidates):
            if og and normalize_key(candidate.name) == og:
                return index
        return 0

    def _resolve_products(
        self, article: Article, slug: str, built: BuiltArticle
    ) -> tuple[Article, dict[str, ProductAssets]]:
        """Busca cada producto; el que no está en Amazon.es se sustituye por otro
        equivalente y, si no lo hay, se quita (regla del dueño). Con menos de
        `MIN_PRODUCTS` válidos el artículo se queda en borrador y no se quita
        nada: lo arregla una persona y así no pierde el texto original."""
        assets: dict[str, ProductAssets] = {}
        unavailable: list[tuple[ProductSection, ProductReport]] = []
        for product in article.products:
            report, product_assets = self._product(product, article.title, slug)
            if report.unavailable:
                unavailable.append((product, report))
                continue
            built.products.append(report)
            assets[product.name] = product_assets
            if report.problem:
                built.missing.append(f"Producto «{product.name}»: {report.problem}")

        used = {r.asin for r in built.products if r.asin}
        removed: list[tuple[str, str]] = []
        kind = self._product_type(article.title) if unavailable and self._assistant else None
        if unavailable and self._assistant and kind is None:
            built.notes.append("Sin sustitutos: Amazon no deja claro el tipo de producto del artículo")
        for product, report in unavailable:
            result = None
            # El modelo barato no siempre responde igual: un segundo intento.
            for _attempt in range(SUBSTITUTE_ATTEMPTS if kind else 0):
                result = self._substitute(article, product, slug, used, built, kind)
                if result is not None:
                    break
            if result is None:
                removed.append((product.name, report.problem))
                continue
            article, new_name, new_report, new_assets = result
            built.products.append(new_report)
            assets[new_name] = new_assets
            used.add(new_report.asin)
            built.notes.append(
                f"«{product.name}»: {report.problem}; sustituido por «{new_name}» ({new_report.asin})"
            )
            if new_report.problem:
                built.missing.append(f"Producto «{new_name}»: {new_report.problem}")

        if removed:
            total = len(article.products)
            valid = total - len(removed)
            kept = "su texto se conserva sin ficha de compra"
            outcome = kept if valid < MIN_PRODUCTS else "se quita"
            built.notes += [f"«{name}»: {problem}; sin sustituto, {outcome}" for name, problem in removed]
            if valid < MIN_PRODUCTS:
                built.missing += [
                    f"Producto «{name}»: no está en Amazon.es y no hay sustituto; {kept}" for name, _ in removed
                ]
                built.missing.append(
                    f"Productos válidos: {valid} de {total}. Con menos de {MIN_PRODUCTS} el artículo se queda en borrador"
                )
            else:
                article = self._remove(article, [name for name, _ in removed], built)
        return article, assets

    def _product_type(self, title: str) -> ProductType | None:
        topic = article_topic(title)
        try:
            return infer_type(topic, self._catalog.search(topic))
        except ServiceUnavailableError:
            raise
        except Exception:
            logger.exception("Búsqueda del tipo de producto fallida para «%s»", topic)
            return None

    def _rewrite(self, article: Article, fragments: list[tuple[Slot, str]], instruction: str,
                 built: BuiltArticle, sources: list[str] | None = None,
                 polish: Callable[[str], str] = str) -> Article:
        if not fragments:
            return article
        texts = self._assistant.rewrite_fragments([text for _, text in fragments], instruction)
        if texts is None:
            built.missing.append("No se pudieron ajustar las menciones al producto cambiado")
            return article
        if sources is not None:
            # Cifras solo del fragmento original o de la ficha del sustituto.
            texts = [grounded_text(new, [old, *sources]) for (_, old), new in zip(fragments, texts)]
        return apply_rewrites(article, [(slot, polish(text)) for (slot, _), text in zip(fragments, texts)])

    def _remove(self, article: Article, removed: list[str], built: BuiltArticle) -> Article:
        old = len(article.products)
        article = prune(article, removed)
        if not self._assistant:
            built.missing.append("Sin IA para quitar las menciones a los productos retirados")
            return article
        instruction = (
            f"En el artículo «{article.title}» se han retirado {', '.join(f'«{n}»' for n in removed)} "
            f"porque no se venden en Amazon.es: ahora compara {len(article.products)} modelos en vez "
            f"de {old}. Quita las referencias a los productos retirados y ajusta los recuentos."
        )
        return self._rewrite(article, fragments_to_rewrite(article, removed, old), instruction, built)

    def _substitute(self, article: Article, product: ProductSection, slug: str, used: set[str],
                    built: BuiltArticle, kind: ProductType):
        """Producto equivalente en Amazon.es, su sección reescrita con los datos de
        su ficha y las menciones del resto del artículo ajustadas."""
        section = section_markdown(product)
        intro = " ".join(plain(b.runs) for b in article.blocks[:3] if isinstance(b, Paragraph))
        context = f"Lo que el artículo dice de todos los modelos: {intro}\n\n{section}"
        query = self._assistant.substitute_query(article.title, section)
        if not query:
            return None
        try:
            results = [
                c for c in self._catalog.search(query)
                if c.asin not in used and not is_bundle_or_accessory(c.title) and kind.matches(c)
            ][:10]
            titles = {c.asin: c.title for c in results}
            facts = [
                replace(f, title=titles.get(f.asin) or f.title)
                for f in self._catalog.facts([c.asin for c in results])
                if f.in_stock
            ]
        except ServiceUnavailableError:
            raise
        except Exception:
            logger.exception("Búsqueda de sustituto fallida para %s", product.name)
            return None
        if not facts:
            return None
        index = self._assistant.choose_substitute(article.title, context, facts)
        if index is None:
            return None
        chosen = facts[index]
        data = self._assistant.write_section(article.title, section, chosen)
        if data is None:
            return None
        # Sin revisión humana: la IA juzga cada afirmación contra la ficha y,
        # además, fuera toda frase con cifras que no constan o que habla de la ficha.
        sources = [chosen.title, chosen.model, *chosen.features]
        verdicts = self._assistant.check_claims(chosen, section_claims(data))
        data = ground_section(keep_supported(data, verdicts), sources) if verdicts is not None else None
        if data is None:
            built.notes.append(f"«{chosen.title[:60]}»: su sección no superó la comprobación de datos")
            return None
        written = data["name"].strip()
        if not written or not names_only_known_codes(written, f"{chosen.brand} {chosen.model}", chosen.title):
            built.notes.append(f"«{written}»: el nombre no es el del producto de Amazon ({chosen.asin}), se descarta")
            return None
        name = complete_model(short_name(written, chosen.model), chosen.model, chosen.title)
        others = [p.name for p in article.products if p is not product]

        def full(text: str) -> str:
            return use_full_name(text, written, name, others)

        def texts(key: str) -> list[str]:
            return [full(text) for text in data[key] if text.strip()]

        new = ProductSection(
            name=name,
            reason=tidy_reason(data.get("reason") or "") or None,
            body=[Paragraph(parse_inline(text)) for text in texts("paragraphs")],
            pros=[parse_inline(text) for text in texts("pros")],
            cons=[parse_inline(text) for text in texts("cons")],
        )
        article = Article(
            title=article.title,
            meta=replace(article.meta, tags=swap_tag(article.meta.tags, product.name, new.name)),
            blocks=[new if block is product else block for block in article.blocks],
        )
        article = drop_tables_mentioning(article, [product.name])
        facts_text = "; ".join(chosen.features[:6])
        instruction = (
            f"En el artículo «{article.title}», el producto «{product.name}» se ha sustituido por "
            f"«{new.name}» porque no se vende en Amazon.es. Datos de «{new.name}» según su ficha: "
            f"{facts_text}. Cambia las menciones a «{product.name}» por «{new.name}» y ajusta lo que "
            f"se dice de él para que sea cierto según esos datos; lo que no conste, quítalo. No "
            f"cambies nada de lo que se dice de los demás productos: "
            f"{', '.join(p.name for p in article.products if p.name != new.name)}."
        )
        article = self._rewrite(article, fragments_to_rewrite(article, [product.name], 0), instruction, built,
                                sources=sources, polish=full)

        report = ProductReport(name=new.name, asin=chosen.asin, amazon_title=chosen.title)
        report.affiliate_url = self._catalog.affiliate_url(chosen.asin)
        report.image_url = self._product_image(chosen.image_url, new.name, slug)
        if report.image_url is None:
            report.problem = "no se pudo preparar la foto sin fondo"
        return article, new.name, report, ProductAssets(image_url=report.image_url,
                                                         affiliate_url=report.affiliate_url)

    def _find_candidates(self, name: str, title: str):
        """Resultados que nombran el modelo; si hay alguno con stock, solo esos."""
        for query in (name, f"{name} {article_topic(title)}"):
            results = self._catalog.search(query)
            passing = [results[i] for i in best_candidates(name, [c.title for c in results])]
            if passing:
                in_stock = self._catalog.in_stock([c.asin for c in passing])
                return [c for c in passing if in_stock.get(c.asin)] or passing
        return []

    def _product(self, product: ProductSection, title: str, slug: str) -> tuple[ProductReport, ProductAssets]:
        report = ProductReport(name=product.name)
        analysis = " ".join(plain(p.runs) for p in product.body)
        reason = None
        if not product.reason and self._assistant:
            reason = self._assistant.product_reason(product.name, analysis, self._reasons)
            if reason:
                self._reasons.append(reason)
        try:
            passing = self._find_candidates(product.name, title)
        except ServiceUnavailableError:
            raise
        except Exception:
            logger.exception("Búsqueda en Amazon fallida para %s", product.name)
            report.problem = "la búsqueda en Amazon falló"
            return report, ProductAssets(reason=reason)
        if not passing:
            report.problem = "no aparece en Amazon.es con ese modelo"
            report.unavailable = True
            return report, ProductAssets(reason=reason)
        exact = exact_name_match(product.name, [c.title for c in passing])
        if exact is not None:
            index = exact
        elif self._assistant:
            try:
                index = self._assistant.choose_product(product.name, analysis, passing)
            except RuntimeError:
                report.problem = "la IA no dio una respuesta válida al confirmar el producto en Amazon"
                return report, ProductAssets(reason=reason)
        else:
            index = 0 if len(passing) == 1 else None
        if index is None:
            titles = "; ".join(f"{c.asin} «{c.title[:70]}»" for c in passing[:4])
            report.problem = f"sin coincidencia clara en Amazon ({titles})"
            report.unavailable = True
            return report, ProductAssets(reason=reason)
        match = passing[index]
        report.asin, report.amazon_title = match.asin, match.title
        report.affiliate_url = self._catalog.affiliate_url(match.asin)
        report.image_url = self._product_image(match.image_url, product.name, slug)
        if report.image_url is None:
            report.problem = "no se pudo preparar la foto sin fondo"
        return report, ProductAssets(image_url=report.image_url, affiliate_url=report.affiliate_url, reason=reason)

    def _product_image(self, url: str | None, name: str, slug: str) -> str | None:
        if not url:
            return None
        # Aquí y no arriba: numpy solo se carga en memoria cuando hay fotos que recortar.
        from app.modules.blog_autopublish.infrastructure.cutout import cut_out

        try:
            raw = self._catalog.download_image(url)
            if raw is None:
                return None
            cutout = cut_out(raw, self._remover.mask)
            webp = product_canvas(cutout.image)
            logger.info("Foto de %s: %s", name, cutout.method.value)
        except CutoutUnavailableError as exc:
            raise CutoutUnavailableError(f"foto de «{name}», {exc}") from exc
        except ServiceUnavailableError:
            raise
        except Exception:
            logger.exception("Foto sin fondo fallida para %s", name)
            return None
        path = f"autopublish/{slug}/{slugify(name)}-{uuid.uuid4().hex[:10]}.webp"
        return self._store.upload(path, webp, "image/webp")
