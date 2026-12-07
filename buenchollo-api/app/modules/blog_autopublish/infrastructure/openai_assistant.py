"""Decisiones y redacción editorial con el modelo más barato de OpenAI (gpt-5-nano).

Cada llamada pide JSON y cualquier fallo devuelve `None`: quien llama decide
qué hacer sin IA (elegir lo determinista o dejar el artículo en borrador).
"""

from __future__ import annotations

import base64
import json
import logging

import requests

from app.modules.blog_autopublish.domain.ports import NO_PHOTO, AmazonCandidate, ProductFacts
from app.modules.blog_autopublish.infrastructure.image_tools import preview_jpeg

logger = logging.getLogger(__name__)

# Veredictos independientes por afirmación de un sustituto (vale lo que todos respaldan).
CLAIM_VOTES = 2

_URL = "https://api.openai.com/v1/chat/completions"


class OpenAIEditorialAssistant:
    def __init__(
        self, api_key: str, model: str = "gpt-5-nano", writer_model: str = "gpt-5-mini", timeout: float = 150.0
    ) -> None:
        self._api_key = api_key
        self._model = model
        # Redactar (sección de un sustituto, menciones); configurable aparte.
        self._writer_model = writer_model
        self._timeout = timeout

    def _ask(self, content: list[dict] | str, effort: str = "low", writer: bool = False) -> dict | None:
        try:
            resp = requests.post(
                _URL,
                headers={"Authorization": f"Bearer {self._api_key}"},
                json={
                    "model": self._writer_model if writer else self._model,
                    "reasoning_effort": effort,
                    "response_format": {"type": "json_object"},
                    "messages": [{"role": "user", "content": content}],
                },
                timeout=self._timeout,
            )
            resp.raise_for_status()
            return json.loads(resp.json()["choices"][0]["message"]["content"])
        except Exception:
            logger.warning("La IA no respondió a una decisión del publicador del blog", exc_info=True)
            return None

    @staticmethod
    def _index(answer: dict | None, size: int) -> int | None:
        if not answer:
            return None
        value = answer.get("index")
        if isinstance(value, int) and 1 <= value <= size:
            return value - 1
        return None

    def choose_cover(self, title: str, images: list[bytes]) -> int | None:
        content: list[dict] = [{
            "type": "text",
            "text": (
                f"Artículo de blog: «{title}». Estas son {len(images)} portadas candidatas, "
                "numeradas desde 1 en el orden en que aparecen. Solo valen fotografías realistas "
                "(foto de producto o de una escena real); una ilustración, un dibujo vectorial, un "
                "icono o un gráfico plano no vale. Entre las fotos, elige la que mejor representa "
                "el tema del artículo a primera vista (producto reconocible, composición limpia, "
                "sin texto deformado). Responde solo JSON: {\"index\": <número, o 0 si ninguna "
                "es una foto realista>, \"reason\": \"...\"}."
            ),
        }]
        for image in images:
            encoded = base64.b64encode(preview_jpeg(image)).decode()
            content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{encoded}", "detail": "low"}})
        answer = self._ask(content)
        if answer and answer.get("index") == 0:
            return NO_PHOTO
        return self._index(answer, len(images))

    def choose_product(self, name: str, context: str, candidates: list[AmazonCandidate]) -> int | None:
        listing = "\n".join(f"{i}. ASIN {c.asin}: {c.title}" for i, c in enumerate(candidates, start=1))
        answer = self._ask(
            f"Busco en Amazon.es exactamente este producto: «{name}».\n"
            f"Contexto del artículo: {context[:900]}\n\n"
            f"Resultados de Amazon:\n{listing}\n\n"
            "Marca TODOS los resultados que sean exactamente ese modelo (misma marca, mismo "
            "modelo y la variante que describe el artículo), aunque haya varios anuncios del mismo "
            "producto. Decide por marca, modelo y variante: cifras como hojas, litros o vatios "
            "pueden variar entre anuncios del mismo modelo y no bastan para descartarlo; el color, "
            "la correa, el tamaño de caja o la conectividad (GPS/Cellular) tampoco, ni una palabra "
            "de serie que el nombre omite («Apple Watch 11» es el «Apple Watch Series 11»). Rechaza "
            "otros modelos, variantes distintas (Slim, S, Mini, Pro, otra capacidad), packs con "
            "accesorios, recambios y accesorios. Responde solo JSON: "
            "{\"matches\": [<números>], \"reason\": \"...\"} (lista vacía si ninguno lo es).",
            effort="medium",
        )
        matches = (answer or {}).get("matches")
        if not isinstance(matches, list):
            # Sin respuesta no se sabe si el producto existe: no se busca sustituto.
            raise RuntimeError("La IA no pudo confirmar el producto")
        valid = [m for m in matches if isinstance(m, int) and 1 <= m <= len(candidates)]
        # Entre anuncios del mismo modelo, el primero en relevancia de Amazon.
        return min(valid) - 1 if valid else None

    def product_reason(self, name: str, analysis: str, taken: list[str] | None = None) -> str | None:
        avoid = f" No repitas ninguno de estos motivos ya usados: {'; '.join(taken)}." if taken else ""
        answer = self._ask(
            f"En un artículo comparativo, el producto «{name}» se describe así:\n{analysis[:1500]}\n\n"
            "Escribe el motivo corto por el que se recomienda, para un subtítulo con el formato "
            "«{nombre}: {motivo}» (p. ej. «la opción más equilibrada», «la mejor para empezar "
            "gastando menos»). En español, minúscula inicial, entre 3 y 8 palabras, sin el nombre "
            f"del producto, sin precios ni comillas.{avoid} Responde solo JSON: {{\"reason\": \"...\"}}."
        )
        reason = (answer or {}).get("reason")
        if not isinstance(reason, str):
            return None
        reason = reason.strip().strip("«»\"'.").strip()
        if not reason or len(reason) > 70 or name.lower() in reason.lower():
            return None
        return reason[:1].lower() + reason[1:]

    def choose_category(self, wanted: str, title: str, options: list[str]) -> int | None:
        listing = "\n".join(f"{i}. {name}" for i, name in enumerate(options, start=1))
        return self._index(
            self._ask(
                f"Artículo «{title}». Su autor propone la categoría «{wanted}», que no existe. "
                f"Categorías existentes del blog:\n{listing}\n\n"
                "Elige la que mejor encaja con el tipo de producto del artículo, con el sentido que "
                "tiene cada categoría en una tienda de tecnología (p. ej. «Monitores» son pantallas de "
                "ordenador, no relojes ni pulseras que monitorizan la actividad). No elijas la "
                "categoría de otro tipo de producto por parecido de palabras; si ninguna encaja de "
                "verdad, elige la más genérica («Accesorios» si existe). Responde solo JSON: "
                "{\"index\": <número>, \"reason\": \"...\"}."
            ),
            len(options),
        )

    # ── sustitutos de productos que no están en Amazon.es ────────────────────

    def substitute_query(self, article_title: str, section: str) -> str | None:
        answer = self._ask(
            f"Artículo «{article_title}». Este producto no se vende en Amazon.es:\n{section[:2000]}\n\n"
            "Escribe una búsqueda corta para Amazon.es (3-6 palabras, sin marca ni modelo) que "
            "encuentre productos del mismo tipo y con el mismo papel en la comparativa (mismas "
            "características clave). Responde solo JSON: {\"query\": \"...\"}."
        )
        query = (answer or {}).get("query")
        return query.strip() if isinstance(query, str) and query.strip() else None

    @staticmethod
    def _facts_listing(candidates: list[ProductFacts]) -> str:
        return "\n".join(
            f"{i}. ASIN {c.asin} — {c.title}\n   " + " | ".join(c.features[:5])
            for i, c in enumerate(candidates, start=1)
        )


    def choose_substitute(self, article_title: str, section: str, candidates: list[ProductFacts]) -> int | None:
        answer = self._ask(
            f"Artículo comparativo «{article_title}». Hay que sustituir este producto, que no se "
            f"vende en Amazon.es:\n{section[:2000]}\n\nCandidatos disponibles en Amazon.es:\n"
            f"{self._facts_listing(candidates)}\n\n"
            "Elige el candidato que mejor ocupa su lugar: mismo tipo de producto, mismo papel en la "
            "comparativa (la característica que lo diferencia en el artículo, gama parecida), el "
            "mismo formato (p. ej. intraurales frente a diadema, de sobremesa frente a portátil) y de "
            "una marca reconocida en España antes que una marca genérica. Tiene que cumplir lo que "
            "el artículo afirma de todos los modelos (p. ej. un nivel de seguridad común). "
            "Descarta accesorios, recambios y packs. Si ninguno encaja de verdad, devuelve null. "
            "Responde solo JSON: {\"index\": <número o null>, \"confidence\": \"alta|media|baja\", "
            "\"reason\": \"...\"}.",
            writer=True,
        )
        if not answer or answer.get("confidence") not in ("alta", "media"):
            return None
        return self._index(answer, len(candidates))

    def write_section(self, article_title: str, section: str, product: ProductFacts) -> dict | None:
        facts = "\n".join(f"- {f}" for f in product.features) or "- (sin viñetas)"
        answer = self._ask(
            f"Artículo comparativo «{article_title}». Esta sección trata de un producto que no se "
            f"vende en Amazon.es y se sustituye por otro:\n\n{section[:2500]}\n\n"
            f"Producto sustituto (ficha de Amazon.es):\nTítulo: {product.title}\nMarca: {product.brand}\n"
            f"Características:\n{facts}\n\n"
            "Escribe la sección del sustituto como la escribiría el mismo autor: mismo tono cercano "
            "y con algo de humor, misma estructura y longitud parecida. Es decir: 2 párrafos de "
            "análisis en prosa (no una lista de características pegadas), 3 ventajas y 2 puntos «a "
            "tener en cuenta» que sean limitaciones reales (no datos neutros). Cada ventaja y cada "
            "punto es una frase completa que empieza en mayúscula y termina en punto. "
            "Usa SOLO datos que aparezcan en la ficha; no inventes cifras, funciones, número de "
            "usuarios, uso recomendado ni comparaciones con otros productos: cada ventaja y cada "
            "punto debe poder señalarse en una línea de la ficha.Puedes usar **negrita** para 1-2 datos clave como "
            "el original. Sin precios. El nombre es marca + modelo comercial, corto y con la marca "
            "bien escrita (p. ej. «Fellowes Powershred 8Cd»; nunca una referencia de catálogo como "
            "«2104571EU»), y el motivo, de 3 a 8 palabras en minúscula, resume su papel en la "
            "comparativa sin decir que es un sustituto. Los puntos «a tener en cuenta» hablan del "
            "producto, nunca de la ficha («la ficha no indica…» o «no se especifica…» no valen): si la ficha no da "
            "limitaciones, usa las que se deducen de sus datos (tamaño, formato, capacidad). "
            "Responde solo JSON: {\"name\": \"...\", \"reason\": \"...\", "
            "\"paragraphs\": [\"...\"], \"pros\": [\"...\"], \"cons\": [\"...\"]}.",
            effort="medium",
            writer=True,
        )
        if not answer:
            return None
        lists = ("paragraphs", "pros", "cons")
        valid = isinstance(answer.get("name"), str) and all(
            isinstance(answer.get(k), list) and answer[k] and all(isinstance(x, str) for x in answer[k])
            for k in lists
        )
        return answer if valid else None

    def check_claims(self, product: ProductFacts, claims: list[str]) -> list[bool] | None:
        """¿Consta cada afirmación en la ficha? Dos veredictos independientes y
        solo vale lo que ambos respaldan: con el modelo barato, un juicio por
        frase es más fiable que pedirle que reescriba."""
        if not claims:
            return []
        facts = "\n".join(f"- {f}" for f in product.features) or "- (sin viñetas)"
        listing = "\n".join(f"{i}. {text}" for i, text in enumerate(claims, start=1))
        prompt = (
            f"Ficha de Amazon.es:\nTítulo: {product.title}\nMarca: {product.brand}\n"
            f"Características:\n{facts}\n\nFrases escritas sobre este producto:\n{listing}\n\n"
            "Para cada frase, di si TODO lo que afirma sobre el producto (datos, cifras, funciones, "
            "comparaciones, valoraciones de calidad como «avanzada» o «estable», historia de la marca) "
            "consta en la ficha o se deduce directamente de ella. Una opinión sin datos nuevos, como "
            "que algo abulta más por ser de diadema, se deduce de la ficha. Un adjetivo que exagera o "
            "interpreta un dato también es una afirmación: «pausas largas» cuando la ficha da 30 minutos "
            "de uso y 10 de descanso no consta (no dice que sean largas). Una frase que habla de la "
            "ficha («la ficha no indica…») es false. Ante la duda, false. Responde solo JSON: "
            "{\"supported\": [true|false, ...]} con un valor por frase, en orden."
        )
        votes = []
        for _ in range(CLAIM_VOTES):
            answer = (self._ask(prompt, effort="medium", writer=True) or {}).get("supported")
            if not isinstance(answer, list) or len(answer) != len(claims):
                return None
            votes.append([value is True for value in answer])
        return [all(column) for column in zip(*votes)]

    def rewrite_fragments(self, fragments: list[str], instruction: str) -> list[str] | None:
        numbered = "\n".join(f"{i}. {text}" for i, text in enumerate(fragments, start=1))
        answer = self._ask(
            f"{instruction}\n\nReescribe cada fragmento con los MÍNIMOS cambios: toca solo las "
            "frases o incisos que hablan del producto retirado (o del recuento); deja IGUAL, palabra "
            "por palabra, todo lo que habla de otros productos. Conserva el estilo y el formato "
            "Markdown (**negrita**, *cursiva*). No añadas información que no te haya dado. Si una "
            "comparación con el producto retirado deja de tener sentido, quita esa comparación. Si "
            "un fragmento solo tenía sentido para el producto retirado, devuelve una cadena vacía "
            "para él. Responde solo JSON: "
            f"{{\"fragments\": [\"...\"]}} con {len(fragments)} elementos en el mismo orden.\n\n"
            f"Fragmentos:\n{numbered}",
            effort="medium",
            writer=True,
        )
        result = (answer or {}).get("fragments")
        if not isinstance(result, list) or len(result) != len(fragments):
            return None
        if not all(isinstance(x, str) for x in result):
            return None
        return result
