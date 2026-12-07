"""Parser del Markdown de los artículos de Drive (formatos ChatGPT y Claude)."""

import pytest

from app.modules.blog_autopublish.domain.article import (
    CONCLUSION_HEADING,
    ArticleParseError,
    Heading,
    Paragraph,
    ProductSection,
    Run,
    parse_article,
    parse_inline,
    plain,
)

CHATGPT = """## Ficha Técnica / Metadatos

* **Título SEO:** Mejores destructoras de papel de 2026
* **Descripción SEO:** Comparativa de destructoras P-4.
* **Slug:** `/blog/destructoras-papel`
* **Extracto:** Cuatro destructoras P-4 para casa.
* **Categoría:** Hogar inteligente y oficina
* **Tags:** destructoras de papel, oficina en casa
* **Alt de portada:** Destructora triturando papel
* **Artículo destacado:** Sí

---

# Mejores destructoras de papel de 2026

Guardas facturas durante años. Las **mejores destructoras** las convierten en *confeti*.

> Este artículo contiene enlaces de afiliado: si compras, recibimos una pequeña comisión.

## Cómo elegir

El dato clave es el [nivel DIN](https://example.com/din).

### Fellowes LX85

La **Fellowes LX85** tritura 12 hojas.

**Ventajas:**

- Ciclo de 20 minutos.
- Ruedas.

**A tener en cuenta:**

- Es voluminosa.

[Comprobar precio en Amazon](MARCADOR_AFILIADO_AMAZON_ES_LX85)

### Rexel Momentum X410

Diez hojas y corte cruzado.

**Ventajas:**

- Papelera de 23 litros.

**A tener en cuenta:**

- Ciclo corto.

## Conclusión

Elige según tu volumen.

## Recursos gráficos

Prompt de la portada: no se publica.
"""

CLAUDE = """# Mejores gafas VR de 2026

Intro del artículo.

### Meta Quest 3: la opción más completa

Análisis de las Quest.

Ventajas

* Mixta de verdad.

Desventajas

* Batería justa.

Comprobar precio actual en Amazon

### Pico 4 Ultra — la alternativa

Análisis de la Pico.

Pros:

* Ligeras.

Contras:

* Menos juegos.

## Conclusión final

Texto final.
"""


def _texts(blocks):
    return [plain(b.runs) if isinstance(b, Paragraph) else b for b in blocks]


def test_formato_chatgpt_lee_metadatos():
    meta = parse_article(CHATGPT).meta
    assert meta.seo_title == "Mejores destructoras de papel de 2026"
    assert meta.seo_description == "Comparativa de destructoras P-4."
    assert meta.slug == "destructoras-papel"
    assert meta.excerpt == "Cuatro destructoras P-4 para casa."
    assert meta.category == "Hogar inteligente y oficina"
    assert meta.tags == ["destructoras de papel", "oficina en casa"]
    assert meta.cover_alt == "Destructora triturando papel"
    assert meta.featured is True


def test_formato_chatgpt_productos_y_secciones():
    article = parse_article(CHATGPT)
    assert article.title == "Mejores destructoras de papel de 2026"
    lx85, rexel = article.products
    assert (lx85.name, lx85.reason) == ("Fellowes LX85", None)
    assert [plain(p) for p in lx85.pros] == ["Ciclo de 20 minutos.", "Ruedas."]
    assert [plain(c) for c in lx85.cons] == ["Es voluminosa."]
    # El enlace marcador de afiliado no se publica (la ficha lleva el enlace).
    assert lx85.extra == []
    assert rexel.name == "Rexel Momentum X410"
    headings = [b for b in article.blocks if isinstance(b, Heading)]
    assert [h.text for h in headings] == ["Cómo elegir", CONCLUSION_HEADING]


def test_quita_aviso_de_afiliados_y_recursos_graficos():
    text = " ".join(str(t) for t in _texts(parse_article(CHATGPT).blocks))
    assert "comisión" not in text
    assert "Prompt de la portada" not in text


def test_enlaces_quedan_en_su_texto_y_negrita_cursiva():
    article = parse_article(CHATGPT)
    first = article.blocks[0]
    assert Run("mejores destructoras", bold=True) in first.runs
    assert Run("confeti", italic=True) in first.runs
    choose = next(b for b in article.blocks if isinstance(b, Paragraph) and "DIN" in plain(b.runs))
    assert plain(choose.runs) == "El dato clave es el nivel DIN."


def test_formato_claude_nombre_motivo_y_etiquetas_alternativas():
    article = parse_article(CLAUDE)
    quest, pico = article.products
    assert (quest.name, quest.reason) == ("Meta Quest 3", "la opción más completa")
    assert (pico.name, pico.reason) == ("Pico 4 Ultra", "la alternativa")
    assert [plain(p) for p in quest.pros] == ["Mixta de verdad."]
    assert [plain(c) for c in quest.cons] == ["Batería justa."]
    assert [plain(p) for p in pico.pros] == ["Ligeras."]
    assert [plain(c) for c in pico.cons] == ["Menos juegos."]
    # «Comprobar precio actual en Amazon» es la llamada a la compra: sobra.
    assert all("Comprobar" not in plain(p.runs) for p in quest.body + quest.extra)
    assert isinstance(article.blocks[-2], Heading) and article.blocks[-2].text == CONCLUSION_HEADING


def test_markdown_escapado_de_google_docs():
    escaped = "\\# Título escapado\n\nTexto con \\*\\*negrita\\*\\*.\n"
    article = parse_article(escaped)
    assert article.title == "Título escapado"
    assert Run("negrita", bold=True) in article.blocks[0].runs


def test_sin_titulo_lanza_error():
    with pytest.raises(ArticleParseError):
        parse_article("Solo texto, sin encabezado.")


def test_seccion_sin_ventajas_no_es_producto():
    article = parse_article("# T\n\n### Un apartado\n\nTexto normal.\n")
    assert not any(isinstance(b, ProductSection) for b in article.blocks)
    assert isinstance(article.blocks[0], Heading)


def test_parse_inline_une_trozos_con_las_mismas_marcas():
    assert parse_inline("a [b](x) c") == (Run("a b c"),)


def test_llamada_a_la_compra_pegada_al_final_del_parrafo():
    md = (
        "# T\n\n### Xiaomi 212W\n\nAnálisis.\n\n**Ventajas:**\n\n- Potente\n\n"
        "Si trabajas fuera, esta es la que amortiza su precio. Comprobar precio actual en Amazon.\n"
    )
    product = parse_article(md).products[0]
    assert [plain(p.runs) for p in product.extra] == ["Si trabajas fuera, esta es la que amortiza su precio."]


def test_frase_del_autor_que_menciona_la_oferta_no_se_corta():
    md = "# T\n\n### X\n\nMerece la pena ver la oferta.\n\n**Ventajas:**\n\n- Bien\n"
    assert plain(parse_article(md).products[0].body[0].runs) == "Merece la pena ver la oferta."


def test_veredicto_tambien_es_la_conclusion():
    article = parse_article("# T\n\n## Veredicto BuenChollo Tech\n\nTexto.\n")
    assert article.blocks[0] == Heading(2, CONCLUSION_HEADING)
