"""Estilo de las portadas del blog (decisión del dueño, 2027-01-02): un solo producto en dibujo de
cómic sobre el azul de la marca, igual en todas. La IA pinta el producto sin fondo; el fondo, la
sombra y el tamaño los pone `infrastructure/cover_canvas.py`. Lógica pura: los textos que reciben la IA
que describe la escena y la que pinta."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping

FRONT, ANGLE, IN_USE = "frontal", "angulo", "uso"
KINDS = (FRONT, ANGLE, IN_USE)
_OLD_KINDS = ("contexto", "detalle", "persona")  # las de las portadas ya publicadas con los estilos anteriores
# Lo que se acepta de la IA. El alt, hasta lo que admite el artículo.
MAX_SCENE, MAX_ALT, MAX_REASON = 3000, 300, 200

# Lienzo: el azul de las letras del logo, más claro donde da la luz, y su sombra marino.
BACKGROUND_LIGHT, BACKGROUND_EDGE, SHADOW = "#1E66DC", "#0E3F98", "#0A2C70"
SHADOW_OFFSET = 22  # px, abajo a la derecha
PRODUCT_WIDTH, PRODUCT_HEIGHT, PRODUCT_AREA = 0.62, 0.78, 0.36  # máximos, sobre el lienzo

_KIND_RULES = {
    FRONT: "el producto visto de frente, o desde arriba si es plano, a la altura de los ojos",
    ANGLE: "el producto de tres cuartos, un poco desde arriba, enseñando la cara que mejor lo identifica",
    IN_USE: (
        "el producto haciendo lo suyo, con la única pieza suya que lo explica mejor (la foto que sale de la cámara, la tapa "
        "abierta, su cable), pegada a él y formando una sola silueta, sin nada proyectado ni flotando. Si no hay ninguna clara, el producto girado hacia el otro lado"
    ),
}

HOUSE_STYLE = (
    "Hand-drawn comic book illustration of one single product, isolated on a fully transparent background. The ink does the "
    "work: a bold, visibly hand-inked black brush outline around the whole silhouette, always equally thick, lively thinner ink "
    "lines inside, solid black spot shadows in the recesses and on the shaded side with a few short brush strokes, flat cel "
    "shading in two tones with hard edges, and a few sharp white highlights. The light always comes from the upper left, so the "
    "shaded side is always the lower right. It must clearly look drawn and inked by a comic artist: NOT a 3D render, NOT a "
    "photograph, NOT an icon or corporate vector picture. "
)
# La gama es fija para que todas combinen con el mismo azul y entre ellas.
_COLOURS = (
    "Strict colour range, the same for the whole collection: clean bright white for the main body, its shaded planes in pale "
    "icy blue-grey; slate graphite with a cool tint for the dark parts; luminous cyan for lenses, lights, screens and trims; and "
    "one small warm amber accent. No other hues, no dull neutral grey, and no blue or navy body, because the picture goes on a "
    "blue background. If the product is known for being dark, its body is slate graphite, clearly lighter than black, with pale "
    "icy edges and sharp highlights, so that it stands out and every part is readable. "
)
_FRAMING = (
    "The product is large, centred and complete, with an empty transparent margin on every side; nothing touches the edge. "
    "Draw only the product: no ground, table, wall, scenery, people, hands, decoration or extra objects, and no cast shadow, "
    "reflection, glow, halo, light beam, smoke, sticker border, frame or background shape. Every part is fully opaque, glass included. It is built as in real life, in one piece and in "
    "correct perspective. Unbranded generic design: no text, letters, numbers, logos, emblems or watermarks anywhere; a "
    "screen shows one or two simple shapes, and keys and buttons are blank. "
)


def kind_of(url: str | None) -> str | None:
    """Variante de una portada nuestra, por el nombre del archivo (`portada-<variante>-…`)."""
    return next((kind for kind in KINDS + _OLD_KINDS if f"/portada-{kind}-" in (url or "")), None)


def is_old_cover(url: str | None) -> bool:
    """Portada que subió el publicador antes de las ilustradas (`portada-<id>.webp`)."""
    return "/blog-images/autopublish/" in (url or "") and kind_of(url) is None


def scene_request(title: str, context: str, kinds: tuple[str, ...], recent: tuple[str, ...]) -> str:
    """Petición a la IA de texto: una escena y su alt por variante."""
    rules = "\n".join(f"- {kind}: {_KIND_RULES[kind]}." for kind in kinds)
    avoid = "\n".join(f"- {alt}" for alt in recent)
    avoid = f"Portadas que salen al lado: no repitas el mismo dibujo.\n{avoid}\n\n" if avoid else ""
    shape = json.dumps({kind: {"scene": "…", "alt": "…"} for kind in kinds}, ensure_ascii=False)
    return (
        f"Artículo de un blog de tecnología: «{title}».\n{context[:1500]}\n\n"
        "Eres el director de arte del blog. Todas las portadas son de la misma colección: un solo producto en dibujo de "
        "cómic, sobre el mismo azul. Se ven en una tarjeta pequeña y en medio segundo hay que saber de qué va el artículo. "
        f"Describe {len(kinds)} dibujos distintos del producto de este artículo:\n{rules}\n\n"
        "Solo el producto: ni superficie, ni lugar, ni personas, ni manos, ni otros objetos. Si va montado, sale la pieza entera "
        "sin la pared ni la puerta. Una cerradura lleva siempre la manilla larga de la puerta, en horizontal, en su misma placa: sin ella parece un mando. Las fotos adjuntas, si las hay, son de los productos reales: "
        "quédate con la forma, las proporciones y las dos o tres piezas que lo hacen reconocible, simplificadas y sin marca. "
        "Nombra el tipo exacto de producto y lo que lo distingue de otros parecidos (un robot cortacésped va solo, sin manillar; "
        "unos auriculares gaming llevan micrófono). Colores: cuerpo blanco con piezas en grafito, o cuerpo en grafito con piezas blancas si el producto se "
        "conoce por ser oscuro; detalles en cian y uno pequeño en ámbar; nunca azul, negro puro ni otro color vivo.\n\n"
        f"{avoid}"
        f"Responde solo JSON con esta forma: {shape}. «scene»: en inglés, dos o tres frases cortas: el producto, su forma, "
        "sus colores y desde dónde se ve. Describe solo lo que se ve, no lo que falta, sin mencionar fondo. No menciones marcas, "
        "modelos, logotipos ni textos. «alt»: texto alternativo en español de lo que se ve, una frase de 60-140 caracteres, "
        "sin marcas, que empieza por «Ilustración de» y acaba en «sobre fondo azul»."
    )


def paint_prompt(scene: str) -> str:
    return f"{HOUSE_STYLE}{_COLOURS}{_FRAMING}Product: {scene}"


def review_request(title: str, kinds: tuple[str, ...], recent_kinds: tuple[str, ...]) -> str:
    """Petición a la IA con visión: la mejor y cuáles no se pueden publicar."""
    listed = ", ".join(f"{number} = {kind}" for number, kind in enumerate(kinds, start=1))
    used = ", ".join(f"«{kind}»" for kind in recent_kinds if kind in kinds)
    variety = (
        f" Las portadas que salen al lado son de tipo {used}: a igualdad, elige otro tipo."
        if used else ""
    )
    return (
        f"Portadas candidatas para el artículo «{title}», en orden ({listed}). Revisa cada una. Recházala si: no "
        "parece una ilustración de cómic con línea de tinta (parece una foto o un render 3D); hay algo más que el producto y "
        "sus piezas (personas, manos, muebles o un lugar; en una pantalla o una foto suya puede haber un dibujo simple); se lee algún texto, número o logotipo; el producto no es del tipo del "
        "artículo, no se reconoce, está cortado, deformado o no podría funcionar así (conectores o cables imposibles); se "
        "pierde en el fondo azul o lleva colores vivos que no son cian o un detalle ámbar; o viene dentro de un recuadro o con el contorno sucio, con halo, "
        "restos o trozos borrados. El fondo azul liso y la sombra plana son iguales en todas y están bien. Entre las válidas elige la "
        "que mejor explica el artículo a primera vista en una tarjeta pequeña."
        f"{variety} Responde solo JSON: {{\"best\": <número, o 0 si ninguna vale>, \"rejected\": "
        "{\"<número>\": \"<motivo breve>\"}}. «rejected» lleva todas las que no valen y solo esas: la elegida nunca está, "
        "y si «best» es 0 están todas."
    )


# Cambia sola con cualquiera de los textos o con el lienzo: lo guardado con otros no se reutiliza (`CoverJob.use_style`).
STYLE_VERSION = hashlib.sha256(
    "".join((scene_request("", "", KINDS, ()), paint_prompt(""), review_request("", KINDS, ()),
             BACKGROUND_LIGHT, BACKGROUND_EDGE, SHADOW, str((SHADOW_OFFSET, PRODUCT_WIDTH, PRODUCT_HEIGHT, PRODUCT_AREA)))).encode()
).hexdigest()[:12]


def read_scene(item: object) -> tuple[str, str] | None:
    """Escena y alt de una variante, o `None` si no sirven."""
    if not isinstance(item, Mapping):
        return None
    scene, alt = item.get("scene"), item.get("alt")
    if not isinstance(scene, str) or not isinstance(alt, str):
        return None
    scene, alt = " ".join(scene.split()), " ".join(alt.split())
    return (scene, alt) if 0 < len(scene) <= MAX_SCENE and 0 < len(alt) <= MAX_ALT else None


def read_review(answer: Mapping, kinds: tuple[str, ...]) -> tuple[str | None, dict[str, str]] | None:
    """La elegida (`None`: no vale ninguna) y el motivo de cada rechazada. `None` si la
    respuesta no es la que se pidió o se contradice."""
    best, rejected = answer.get("best"), answer.get("rejected")
    if type(best) is not int or not 0 <= best <= len(kinds) or not isinstance(rejected, Mapping):
        return None
    numbers = {str(number): kind for number, kind in enumerate(kinds, start=1)}
    reasons = {}
    for number, reason in rejected.items():
        if number not in numbers or not isinstance(reason, str) or not reason.strip():
            return None
        reasons[numbers[number]] = " ".join(reason.split())[:MAX_REASON]
    chosen = kinds[best - 1] if best else None
    if chosen in reasons or (chosen is None and len(reasons) != len(kinds)):
        return None
    return chosen, reasons
