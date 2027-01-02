"""ArticleBuilder con adaptadores falsos: sin Drive, Amazon, rembg ni OpenAI reales."""

import io

from PIL import Image

from app.modules.blog.domain.content import validate_document
from app.modules.blog_autopublish.application.builder import ArticleBuilder, Category
from app.modules.blog_autopublish.domain.cover_style import KINDS
from app.modules.blog_autopublish.domain.ports import (
    AmazonCandidate,
    CoverSet,
    FileRef,
    FolderRef,
    GeneratedCover,
    ProductFacts,
)

ARTICLE = """* **Título SEO:** Mejores destructoras
* **Descripción SEO:** Tres destructoras P-4.
* **Extracto:** Comparamos tres modelos P-4.
* **Categoría:** Oficina
* **Tags:** destructoras
* **Alt de portada:** Una destructora
* **Artículo destacado:** Sí

# Mejores destructoras de papel de 2026

Hemos comparado tres modelos P-4.

### Fellowes LX85: para oficina

Tritura 12 hojas.

**Ventajas:**

- Ciclo largo.

**A tener en cuenta:**

- Voluminosa.

### Rexel Momentum X410: la equilibrada

Diez hojas.

**Ventajas:**

- Papelera grande.

**A tener en cuenta:**

- Ciclo corto.

### Hama Premium M10: la barata

Muy barata. La Hama Premium M10 es básica.

**Ventajas:**

- Precio.

**A tener en cuenta:**

- Poca capacidad.

## Conclusión

La Hama Premium M10 es para empezar; la Fellowes LX85, para oficinas.
"""


def _png(mode: str = "RGB") -> bytes:
    image = Image.new(mode, (200, 200), (10, 10, 10, 255) if mode == "RGBA" else (10, 10, 10))
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


class FakeSource:
    def __init__(self):
        self.files = {
            "md": ARTICLE.encode(),
            "c1": _png(),
            "c2": _png(),
        }

    def list_pending_folders(self):
        return []

    def list_files(self, folder_id):
        return [
            FileRef("md", "[ChatGPT] - Destructoras.md", "text/markdown"),
            FileRef("notes", "notas.md", "text/markdown"),
            FileRef("c1", "portada-1.png", "image/png"),
            FileRef("c2", "portada-2.png", "image/png"),
        ]

    def download(self, file_id):
        return self.files[file_id]

    def move_to_published(self, folder_id):
        raise AssertionError("el builder no mueve carpetas")


class FakeCatalog:
    LISTINGS = {
        "Fellowes LX85": [AmazonCandidate("B0LX85", "Fellowes LX85 - Trituradora P-4", "https://m.media-amazon.com/lx85.jpg")],
        "Rexel Momentum X410": [AmazonCandidate("B0X410", "Rexel Momentum X410 destructora", "https://m.media-amazon.com/x410.jpg")],
    }

    def check(self):
        pass

    def search(self, keywords):
        if keywords == "destructoras de papel":  # el tema: fija el tipo de producto
            return [AmazonCandidate(f"T{i}", "Destructora de papel", None, frozenset({"destructoras"})) for i in range(5)]
        if keywords == "destructora minicorte":
            return [
                AmazonCandidate("B0LX85", "Fellowes LX85 - Trituradora P-4", "https://m.media-amazon.com/lx85.jpg"),
                AmazonCandidate("B012MS", "Fellowes Powershred 12Ms Destructora de papel",
                                "https://m.media-amazon.com/12ms.jpg", frozenset({"destructoras"})),
            ]
        return next((v for k, v in self.LISTINGS.items() if keywords.startswith(k)), [])

    def facts(self, asins):
        return [
            ProductFacts(a, f"Producto {a}", "Fellowes", ["12 hojas", "Partículas de 4x12 mm"],
                         f"https://m.media-amazon.com/{a}.jpg", True)
            for a in asins
        ]

    def in_stock(self, asins):
        return {a: True for a in asins}

    def download_image(self, url):
        photo = Image.new("RGB", (200, 200), "white")
        photo.paste((10, 10, 10), (20, 20, 180, 180))
        buffer = io.BytesIO()
        photo.save(buffer, "PNG")
        return buffer.getvalue()

    def affiliate_url(self, asin):
        return f"https://www.amazon.es/dp/{asin}?tag=test-21"


class FakeRemover:
    def mask(self, image, model):
        size = Image.open(io.BytesIO(image)).size
        buffer = io.BytesIO()
        Image.new("L", size, 255).save(buffer, "PNG")
        return buffer.getvalue()


class FakeStore:
    def __init__(self):
        self.uploads = []

    def upload(self, path, data, content_type):
        self.uploads.append((path, content_type))
        return f"https://cdn.test/{path}"


class FakeCovers:
    """Las tres variantes, con «detalle» como la mejor; `error` en su lugar si se pasa."""

    def __init__(self, error: Exception | None = None):
        self.error = error
        self.briefs = []

    def generate(self, brief, job=None):
        self.briefs.append(brief)
        if self.error:
            raise self.error
        context, detail, person = (GeneratedCover(kind, _png(), f"Ilustración de {kind}") for kind in KINDS)
        for cover in (context, detail, person) if job else ():
            job.add(cover)  # como el generador de verdad
        return CoverSet(best=detail, others=(context, person))


class FakeAssistant:
    def __init__(self, substitute=True, invent=False, checks=True):
        self.substitute = substitute
        self.invent = invent
        self.checks = checks
        self.rewrites = []
        self.verified = []

    def choose_product(self, name, context, candidates):
        return 0

    def product_reason(self, name, analysis, taken=None):
        return None

    def choose_category(self, wanted, title, options):
        return None

    def substitute_query(self, article_title, section):
        return "destructora minicorte" if self.substitute else None

    def choose_substitute(self, article_title, section, candidates):
        assert [c.asin for c in candidates] == ["B012MS"], "no ofrece productos ya usados"
        return 0

    def write_section(self, article_title, section, product):
        if self.invent:
            # Fallos reales de gpt-5-nano/mini al reescribir la 12Ms.
            return {
                "name": "Fellowes Powershred 12Ms",
                "reason": "minicorte para casa",
                "paragraphs": [
                    "Tritura **12 hojas** en partículas de 4x12 mm. Necesita pausas largas entre tandas.",
                    "Diseñada para 1-3 usuarios.",
                ],
                "pros": ["Partículas de 4x12 mm.", "Papelera de 25 litros."],
                "cons": ["Capacidad de 12 hojas.", "La ficha no indica el nivel de ruido."],
            }
        return {
            "name": "Fellowes Powershred 12Ms",
            "reason": "minicorte para casa",
            "paragraphs": ["Tritura **12 hojas** en partículas de 4x12 mm."],
            "pros": ["Partículas pequeñas."],
            "cons": ["Capacidad de 12 hojas."],
        }

    def check_claims(self, product, claims):
        self.verified.append(claims)
        if not self.checks:
            return None
        # La IA detecta lo que no consta en la ficha… aunque no todo.
        return ["pausas largas" not in c for c in claims]

    def rewrite_fragments(self, fragments, instruction):
        self.rewrites.append((fragments, instruction))
        extra = " Aguanta 35 horas seguidas." if self.invent else ""
        return [f.replace("Hama Premium M10", "Fellowes Powershred 12Ms") + extra for f in fragments]


FOLDER = FolderRef("folder-1", "Destructoras", "2026-12-01T10:00:00Z")
CATEGORIES = [Category("cat-1", "Oficina"), Category("cat-2", "Audio")]


def _builder(assistant):
    store = FakeStore()
    return ArticleBuilder(FakeSource(), FakeCatalog(), FakeRemover(), store, assistant, FakeCovers()), store


def _texts(doc):
    """Texto de cada párrafo y encabezado, también dentro de listas, tablas y recuadros."""
    texts = []

    def walk(node):
        if node["type"] in ("paragraph", "heading"):
            texts.append("".join(c.get("text", "") for c in node.get("content", [])))
            return
        for child in node.get("content", []):
            walk(child)

    walk(doc)
    return texts


def test_articulo_completo_con_sustituto():
    assistant = FakeAssistant()
    builder, store = _builder(assistant)
    built = builder.build(FOLDER, CATEGORIES)

    assert built.complete, built.missing
    fields = built.fields
    assert fields["slug"] == "mejores-destructoras-de-papel-de-2026"
    assert fields["category_id"] == "cat-1"
    assert fields["is_featured"] is False, "destacar es a mano, diga lo que diga la ficha"
    assert fields["cover_image_url"].endswith(".webp")
    assert any("Portada generada con IA" in n for n in built.notes)
    assert [p.asin for p in built.products] == ["B0LX85", "B0X410", "B012MS"]
    assert any("sustituido por «Fellowes Powershred 12Ms»" in n for n in built.notes)

    validate_document(fields["content"], allowed_affiliate_domains=frozenset({"amazon.es"}))
    texts = _texts(fields["content"])
    assert "Fellowes Powershred 12Ms: minicorte para casa" in texts
    assert not any("Hama" in t for t in texts)
    # Solo se reescriben los fragmentos que nombran el producto sustituido.
    fragments, instruction = assistant.rewrites[0]
    assert fragments == ["La **Hama Premium M10** es para empezar; la **Fellowes LX85**, para oficinas."] or \
        fragments == ["La Hama Premium M10 es para empezar; la Fellowes LX85, para oficinas."]
    assert "Rexel Momentum X410" in instruction
    cards = [n for n in fields["content"]["content"] if n["type"] == "productRecommendation"]
    assert [c["attrs"]["affiliate_url"] for c in cards] == [
        "https://www.amazon.es/dp/B0LX85?tag=test-21",
        "https://www.amazon.es/dp/B0X410?tag=test-21",
        "https://www.amazon.es/dp/B012MS?tag=test-21",
    ]
    assert all(path.startswith("autopublish/mejores-destructoras-de-papel-de-2026/") for path, _ in store.uploads)


def test_la_seccion_del_sustituto_se_queda_solo_con_datos_de_la_ficha():
    assistant = FakeAssistant(invent=True)
    builder, _ = _builder(assistant)
    built = builder.build(FOLDER, CATEGORIES)

    assert built.complete, built.missing
    assert assistant.verified, "hay segunda pasada contra la ficha"
    texts = _texts(built.fields["content"])
    joined = " ".join(texts)
    assert "Tritura 12 hojas en partículas de 4x12 mm." in texts
    for invented in ("pausas largas", "1-3 usuarios", "25 litros", "La ficha", "35 horas"):
        assert invented not in joined, invented
    assert "Partículas de 4x12 mm." in texts
    assert "Capacidad de 12 hojas." in texts


def test_sin_veredicto_de_la_ia_el_sustituto_no_se_publica():
    builder, _ = _builder(FakeAssistant(checks=False))
    built = builder.build(FOLDER, CATEGORIES)

    assert [p.asin for p in built.products] == ["B0LX85", "B0X410"]
    assert any("no superó la comprobación de datos" in n for n in built.notes)
    assert any("sin sustituto, se quita" in n for n in built.notes)


def test_sin_sustituto_se_quita_el_producto_y_se_ajustan_menciones():
    assistant = FakeAssistant(substitute=False)
    builder, _ = _builder(assistant)
    built = builder.build(FOLDER, CATEGORIES)

    assert [p.asin for p in built.products] == ["B0LX85", "B0X410"]
    assert any("sin sustituto, se quita" in n for n in built.notes)
    fragments, instruction = assistant.rewrites[0]
    assert "ahora compara 2 modelos en vez de 3" in instruction
    assert any("tres modelos" in f for f in fragments)


class OnlyFellowes(FakeCatalog):
    LISTINGS = {"Fellowes LX85": FakeCatalog.LISTINGS["Fellowes LX85"]}


def test_con_un_solo_valido_no_se_poda_y_se_explica():
    assistant = FakeAssistant(substitute=False)
    built = ArticleBuilder(FakeSource(), OnlyFellowes(), FakeRemover(), FakeStore(), assistant, FakeCovers()).build(FOLDER, CATEGORIES)

    assert not built.complete
    assert [p.asin for p in built.products] == ["B0LX85"]
    text = "\n".join(_texts(built.fields["content"]))
    assert "Diez hojas." in text and "Muy barata. La Hama Premium M10 es básica." in text
    assert "Hemos comparado tres modelos P-4." in text and not assistant.rewrites
    assert built.missing == [
        "Producto «Rexel Momentum X410»: no está en Amazon.es y no hay sustituto; su texto se conserva sin ficha de compra",
        "Producto «Hama Premium M10»: no está en Amazon.es y no hay sustituto; su texto se conserva sin ficha de compra",
        "Productos válidos: 1 de 3. Con menos de 2 el artículo se queda en borrador",
    ]
    assert not any("se quita" in n for n in built.notes)
    assert sum("su texto se conserva sin ficha de compra" in n for n in built.notes) == 2


def test_categoria_inexistente_y_sin_ia_queda_en_borrador():
    builder, _ = _builder(None)
    built = builder.build(FOLDER, [Category("cat-2", "Audio")])

    assert not built.complete
    assert any("Categoría «Oficina» sin equivalente" in m for m in built.missing)
    # Sin IA no hay sustituto y quitar el producto deja menciones sin ajustar.
    assert any("Sin IA" in m for m in built.missing)


def test_el_titulo_seo_se_guarda_sin_la_marca():
    from app.modules.blog_autopublish.application.builder import clean_seo_title

    assert clean_seo_title("Mejores SAI de 2026 | BuenChollo") == "Mejores SAI de 2026"
    assert clean_seo_title("Mejores SAI – BuenChollo Tech ") == "Mejores SAI"
    assert clean_seo_title("Mejores SAI de 2026") == "Mejores SAI de 2026"


class OmenAssistant(FakeAssistant):
    """La IA acorta el nombre del sustituto, como con el HP OMEN 27q (2026-12-27)."""

    code = ""

    def write_section(self, article_title, section, product):
        return {
            "name": f"HP OMEN 27q{self.code}",
            "reason": "qhd fluido",
            "paragraphs": ["El HP OMEN 27q es fluido."],
            "pros": ["El OMEN 27q G3 es nítido."],
            "cons": ["Voluminoso."],
        }

    def rewrite_fragments(self, fragments, instruction):
        self.rewrites.append((fragments, instruction))
        return [f.replace("Hama Premium M10", "HP OMEN 27q G3") for f in fragments]


class OmenCatalog(FakeCatalog):
    def facts(self, asins):
        title = "HyperX OMEN Monitor gaming 27q, QHD"
        return [ProductFacts(a, title, "HP", ("Panel QHD",), "https://m.media-amazon.com/o.jpg", True, "OMEN 27q G3")
                for a in asins]

    def search(self, keywords):
        found = super().search(keywords)
        if keywords != "destructora minicorte":
            return found
        title = "HyperX OMEN Monitor gaming 27q, destructora de papel QHD"
        return [AmazonCandidate("B012MS", title, "https://m.media-amazon.com/o.jpg", frozenset({"destructoras"}))]


def test_el_sustituto_se_nombra_con_el_modelo_de_amazon_en_todo_el_articulo():
    assistant = OmenAssistant()
    built = ArticleBuilder(FakeSource(), OmenCatalog(), FakeRemover(), FakeStore(), assistant, FakeCovers()).build(FOLDER, CATEGORIES)

    assert built.complete, built.missing
    texts = _texts(built.fields["content"])
    assert "HP OMEN 27q G3: QHD fluido" in texts
    assert "QHD fluido" in texts, "también en la tabla"
    assert "El HP OMEN 27q G3 es fluido." in texts
    assert "El OMEN 27q G3 es nítido." in texts, "la cifra del modelo consta: no se quita"
    assert "La HP OMEN 27q G3 es para empezar; la Fellowes LX85, para oficinas." in texts
    assert "«HP OMEN 27q G3»" in assistant.rewrites[0][1]
    assert not [t for t in texts if "27q" in t and "27q G3" not in t]


def test_todas_las_menciones_cortas_llevan_el_modelo_aunque_una_ya_este_completa():
    assistant = OmenAssistant()
    write = assistant.write_section
    paragraph = "El HP OMEN 27q G3 es bueno. El HP OMEN 27q brilla y el OMEN 27q es nítido."
    assistant.write_section = lambda *args: {**write(*args), "paragraphs": [paragraph]}
    assistant.rewrite_fragments = lambda fragments, instruction: [
        f.replace("Hama Premium M10", "HP OMEN 27q") for f in fragments]
    built = ArticleBuilder(FakeSource(), OmenCatalog(), FakeRemover(), FakeStore(), assistant, FakeCovers()).build(FOLDER, CATEGORIES)

    texts = " ".join(_texts(built.fields["content"]))
    assert "El HP OMEN 27q G3 brilla y el OMEN 27q G3 es nítido." in texts
    assert "La HP OMEN 27q G3 es para empezar" in texts, "también en el resto del artículo"
    assert texts.count("27q") == texts.count("27q G3")


def test_el_nombre_largo_del_sustituto_no_pierde_su_modelo():
    class Catalog(OmenCatalog):
        def facts(self, asins):
            title = "Logitech G PRO X SUPERLIGHT 2 Ratón Gaming"
            return [ProductFacts(a, title, "Logitech G", ("Ratón ligero",), "https://m.media-amazon.com/o.jpg", True,
                                 "PRO X SUPERLIGHT 2") for a in asins]

    assistant = OmenAssistant()
    write = assistant.write_section
    assistant.write_section = lambda *args: {**write(*args), "name": "Logitech G PRO X SUPERLIGHT 2",
                                             "paragraphs": ["Ratón ligero."], "pros": ["Ligero."]}
    built = ArticleBuilder(FakeSource(), Catalog(), FakeRemover(), FakeStore(), assistant, FakeCovers()).build(FOLDER, CATEGORIES)

    assert "Logitech G PRO X SUPERLIGHT 2" in [p.name for p in built.products]


def test_un_sustituto_con_el_codigo_de_otro_modelo_se_descarta():
    assistant = OmenAssistant()
    assistant.code = " G2"
    built = ArticleBuilder(FakeSource(), OmenCatalog(), FakeRemover(), FakeStore(), assistant, FakeCovers()).build(FOLDER, CATEGORIES)

    assert [p.asin for p in built.products] == ["B0LX85", "B0X410"]
    assert any("«HP OMEN 27q G2»" in n and "no es el del producto" in n for n in built.notes)


def test_un_sustituto_sin_nombre_se_descarta():
    assistant = OmenAssistant()
    write = assistant.write_section
    assistant.write_section = lambda *args: {**write(*args), "name": " "}
    built = ArticleBuilder(FakeSource(), OmenCatalog(), FakeRemover(), FakeStore(), assistant, FakeCovers()).build(FOLDER, CATEGORIES)

    assert [p.asin for p in built.products] == ["B0LX85", "B0X410"]


def test_el_parentesis_que_opina_no_se_usa_al_buscar():
    source, catalog, searched = FakeSource(), FakeCatalog(), []
    source.files["md"] = ARTICLE.replace("### Fellowes LX85: para oficina", "### Fellowes LX85 (la de oficina)").encode()
    search = catalog.search
    catalog.search = lambda keywords: searched.append(keywords) or search(keywords)
    built = ArticleBuilder(source, catalog, FakeRemover(), FakeStore(), FakeAssistant(), FakeCovers()).build(FOLDER, CATEGORIES)

    assert "Fellowes LX85" in searched and not any("(" in k for k in searched)
    assert "Fellowes LX85: la de oficina" in _texts(built.fields["content"])
