"""Estilo de las portadas del blog (decisión del dueño, 2027-01-02): ilustración de
cómic minimalista, con un solo foco (el producto) y el fondo casi vacío. Lógica pura: los
textos que reciben la IA que describe la escena y la que pinta."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping

CONTEXT, DETAIL, PERSON = "contexto", "detalle", "persona"
KINDS = (CONTEXT, DETAIL, PERSON)
# Lo que se acepta de la IA. El alt, hasta lo que admite el artículo.
MAX_SCENE, MAX_ALT, MAX_REASON = 3000, 300, 200

_KIND_RULES = {
    CONTEXT: (
        "el producto (uno; dos o tres modelos solo si enseñarlos juntos explica mejor el artículo) con UNA sola "
        "insinuación del lugar donde se usa (una mesa, una puerta, un suelo o césped liso que ocupa todo el tercio de "
        "abajo), sin nada más encima ni detrás y sin personas ni manos"
    ),
    DETAIL: (
        "un solo producto, enorme y de tres cuartos, apoyado sobre el color de fondo (o montado en él, si va montado), "
        "con su sombra; ni lugar, ni personas, ni manos"
    ),
    PERSON: (
        "solo si ver a alguien usándolo ayuda a entender el producto: una persona adulta ficticia, de medio cuerpo, con "
        "el fondo liso y el producto entero, grande y sin tapar. Si no ayuda, el producto solo, sin nadie, desde un "
        "ángulo distinto al de las otras"
    ),
}

# Se reparten según el slug para que la cuadrícula del blog no salga de un solo color; las sombras
# azul marino y el filo de neón son comunes. El nombre va en el alt («fondo amarillo»): así se
# sabe cuáles llevan las portadas de al lado.
_PALETTES = {
    "azul marino": "deep navy blue background, cyan neon line on the product",
    "amarillo": "golden yellow background, cyan neon line on the product",
    "cian": "bright cyan background, magenta neon line on the product",
    "azul noche": "very dark midnight blue background, orange neon line on the product",
    "coral": "coral red background, cyan neon line on the product",
    "verde azulado": "deep teal green background, lime neon line on the product",
    "azul eléctrico": "vivid cobalt blue background, yellow neon line on the product",
    "magenta": "deep magenta background, cyan neon line on the product",
    "celeste": "pale sky blue background, hot pink neon line on the product",
    "naranja": "warm orange background, cyan neon line on the product",
}
_PEOPLE = (
    "a woman around 30 with short black bob hair and a plain teal jacket",
    "a man around 35 with a trimmed beard, glasses and a plain mustard overshirt",
    "a Black woman around 28 with long braids and a plain magenta sweatshirt",
    "a man around 30 with a shaved fade haircut and a plain cream hoodie",
    "a red-haired woman around 35 with freckles and a plain dark green jacket",
    "an East Asian man around 27 with messy hair and a plain purple sweatshirt",
    "a woman around 40 with silver-streaked hair tied back and a plain burgundy sweater",
    "a South Asian man around 32 with wavy hair and a plain orange jacket",
    "a blonde woman around 27 with a side braid and a plain white sweatshirt",
    "a Black man around 38 with short dreadlocks and a plain cobalt blue jacket",
)

HOUSE_STYLE = (
    "Hand-drawn comic book illustration, minimalist. The ink does the work: bold, visibly hand-inked black brush "
    "outlines of varying width around every shape, solid black spot shadows, a few short ink strokes on the darkest "
    "side of the product, and cel shading in two flat tones with hard edges, like a printed comic. Saturated flat "
    "colour, the product in its own real colours, a navy shadow on the surface, a few sharp white highlights and one "
    "thin neon-coloured line along one side of the product only, never all around it nor anywhere else, without blur or"
    " glow. It must clearly look drawn by a comic artist: NOT a 3D render, NOT a product photo, NOT a smooth airbrushed"
    " or corporate vector picture; no soft gradients on the product. Two or three dominant colours in the whole "
    "picture. "
)
_FRAMING = (
    "Wide landscape composition with a single focal point: the product, centred, large and instantly recognisable in a "
    "small thumbnail, filling about 60% of the height with clear space above and below. Everything around it is empty: "
    "one plain flat colour and plenty of free space, without border or frame. If the scene has a table, floor or grass,"
    " it fills the whole lower part of the picture. Draw only what the scene names and nothing else: no scenery, "
    "furniture, decoration or extra objects. Keep everything that matters inside the central 75% of the width and the "
    "central 80% of the height, because the image is cropped. The product is built as in real life, in one piece, "
    "resting on a surface or fixed where it belongs, and its colour stands out clearly from the background. Unbranded "
    "generic design: no text, letters, numbers, logos, emblems or watermarks anywhere; a screen shows one or two simple"
    " shapes, and keys and buttons are blank. "
)
# Solo si la escena lleva a alguien: nombrar las manos hace que las pinte en todas.
_WITH_PERSON = (
    "Exactly one person, a fictional adult, not a real or famous one, with correct anatomy, five fingers per hand and "
    "free space above the head. "
)
_WITHOUT_PERSON = "Still life: the product alone, nobody in the picture. "


def kind_of(url: str | None) -> str | None:
    """Variante de una portada nuestra, por el nombre del archivo (`portada-<variante>-…`)."""
    return next((kind for kind in KINDS if f"/portada-{kind}-" in (url or "")), None)


def is_old_cover(url: str | None) -> bool:
    """Portada que subió el publicador antes de las ilustradas (`portada-<id>.webp`)."""
    return "/blog-images/autopublish/" in (url or "") and kind_of(url) is None


def _seed(slug: str, salt: str) -> int:
    return int(hashlib.sha256(f"{salt}:{slug}".encode()).hexdigest(), 16)


def _palettes(slug: str, count: int, recent: tuple[str, ...]) -> list[str]:
    """Una por variante, sin las de las portadas de al lado."""
    names = list(_PALETTES)
    start = _seed(slug, "fondo") % len(names)
    used = [name for name in names if any(f"fondo {name}" in alt.lower() for alt in recent)]
    return sorted(names[start:] + names[:start], key=lambda name: name in used)[:count]


def scene_request(title: str, slug: str, context: str, kinds: tuple[str, ...], recent: tuple[str, ...]) -> str:
    """Petición a la IA de texto: una escena y su alt por variante."""
    palettes = _palettes(slug, len(kinds), recent)
    rules = "\n".join(
        f"- {kind}: {_KIND_RULES[kind]}. Color: «fondo {name}» ({_PALETTES[name]})." for kind, name in zip(kinds, palettes)
    )
    avoid = "\n".join(f"- {alt}" for alt in recent)
    avoid = f"Portadas que salen al lado: no repitas su composición ni su personaje.\n{avoid}\n\n" if avoid else ""
    shape = json.dumps(
        {kind: {"scene": "…", "alt": "…", **({"person": True} if kind == PERSON else {})} for kind in kinds},
        ensure_ascii=False,
    )
    person = f" «person», solo en «{PERSON}»: true si sale alguien, false si va el producto solo." if PERSON in kinds else ""
    return (
        f"Artículo de un blog de tecnología: «{title}».\n{context[:1500]}\n\n"
        "Eres el director de arte del blog. Las portadas son ilustraciones de cómic MINIMALISTAS: se ven en una tarjeta "
        "pequeña y en medio segundo hay que saber de qué va el artículo. Un solo foco, el producto, grande; el resto, vacío. "
        f"Describe {len(kinds)} portadas distintas para este artículo:\n{rules}\n\n"
        "No añadas nada que no sea imprescindible: ni ciudad, edificios, ventanas con vistas, plantas, lámparas, muebles, "
        "tazas, libros, cables sueltos, accesorios, carteles, reflejos ni lluvia. Si dudas de un objeto, quítalo. "
        "El producto se usa como en la realidad (colocado, enchufado y orientado bien). Lo que va montado se ve montado: el "
        "fondo liso es la propia pared o puerta, y una cerradura lleva debajo la manilla de la puerta. Las fotos adjuntas, si las hay, son "
        "de los productos reales: quédate con la forma, las proporciones, el color y las dos o tres piezas que lo hacen reconocible, "
        "simplificadas y sin marca. Nombra el tipo exacto de producto y lo que lo distingue de otros parecidos (un robot "
        "cortacésped va solo, sin manillar; unos auriculares gaming llevan micrófono). Si su color se confunde con el fondo, "
        "dale otro de los suyos reales.\n"
        f"Si hay una persona, es {_PEOPLE[_seed(slug, 'persona') % len(_PEOPLE)]}.\n\n"
        f"{avoid}"
        f"Responde solo JSON con esta forma: {shape}. «scene»: en inglés, dos o tres frases cortas: el producto, su forma y su color, "
        "cómo está colocado, y el fondo con su color. Describe solo lo que se ve, no lo que falta. No menciones marcas, "
        "modelos, logotipos ni textos. «alt»: texto alternativo en español de lo que se ve, una frase de 60-140 caracteres, "
        "sin marcas, que empieza por «Ilustración de» y acaba con el color de esa portada, escrito igual que arriba y en español "
        f"(«… sobre fondo <color>»).{person}"
    )


def paint_prompt(scene: str, person: bool) -> str:
    people = _WITH_PERSON if person else _WITHOUT_PERSON
    return f"{HOUSE_STYLE}{_FRAMING}{people}Scene: {scene}"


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
        "parece una ilustración de cómic con línea de tinta (parece una foto o un render 3D); está recargada: hay objetos "
        "que no son el producto ni hacen falta para entenderlo, el fondo no está casi vacío o no se sabe dónde mirar; se "
        "ve una ciudad, edificios o un paisaje; se lee algún texto, número o logotipo; el producto no es del tipo del "
        "artículo, no se reconoce, está cortado por el borde o tapado, flota, está deformado o no podría funcionar así "
        "(conectores o cables imposibles; lo que va en una pared o una puerta puede estar montado sobre el fondo liso); o "
        "hay manos, caras u objetos mal dibujados. Entre las válidas elige la más simple y la que mejor explica el artículo a primera vista en una tarjeta pequeña."
        f"{variety} Responde solo JSON: {{\"best\": <número, o 0 si ninguna vale>, \"rejected\": "
        "{\"<número>\": \"<motivo breve>\"}}. «rejected» lleva todas las que no valen y solo esas: la elegida nunca está, "
        "y si «best» es 0 están todas."
    )


# Cambia sola con cualquiera de los textos: lo guardado con otros no se reutiliza (`CoverJob.use_style`).
STYLE_VERSION = hashlib.sha256(
    "".join((
        scene_request("", "", "", KINDS, ()), *_PALETTES.values(), *_PEOPLE,
        paint_prompt("", True), paint_prompt("", False), review_request("", KINDS, ()),
    )).encode()
).hexdigest()[:12]


def read_scene(item: object, kind: str) -> tuple[str, str, bool] | None:
    """Escena, alt y si sale alguien (solo puede en «persona»), o `None` si no sirven."""
    if not isinstance(item, Mapping):
        return None
    scene, alt = item.get("scene"), item.get("alt")
    person = item.get("person") if kind == PERSON else False
    if not isinstance(scene, str) or not isinstance(alt, str) or not isinstance(person, bool):
        return None
    scene, alt = " ".join(scene.split()), " ".join(alt.split())
    return (scene, alt, person) if 0 < len(scene) <= MAX_SCENE and 0 < len(alt) <= MAX_ALT else None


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
