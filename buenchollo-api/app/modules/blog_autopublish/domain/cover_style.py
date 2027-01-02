"""Estilo de las portadas del blog (decisión del dueño, 2027-01-02): ilustración de
cómic urbano con neón, como la cabecera de la web. Lógica pura: los textos que
reciben la IA que describe la escena y la que pinta."""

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
        "los productos del artículo (2-4, de modelos distintos) en el lugar donde se usan de verdad, en primer "
        "término y grandes; puede haber alguien al fondo, pequeño"
    ),
    DETAIL: (
        "primer plano de un solo producto (dos como mucho), enorme, con sus materiales, botones, puertos y "
        "pantalla bien dibujados; sin personas"
    ),
    PERSON: (
        "una persona adulta ficticia usando el producto de forma natural; el producto se ve entero, grande y en "
        "primer término, y ni las manos ni el cuerpo lo tapan"
    ),
}

# Se reparten según el slug para que la cuadrícula del blog no repita la misma imagen.
_PEOPLE = (
    "a woman around 30 with short black bob hair and a teal bomber jacket",
    "a man around 35 with a trimmed beard, glasses and a mustard overshirt",
    "a Black woman around 28 with long braids and a magenta windbreaker",
    "a man around 30 with a shaved fade haircut and a cream hoodie with cyan details",
    "a red-haired woman around 35 with freckles and a dark green utility jacket",
    "an East Asian man around 27 with messy hair and a purple varsity jacket",
    "a woman around 40 with silver-streaked hair tied back and a burgundy knit sweater",
    "a South Asian man around 32 with wavy hair and an orange technical vest",
    "a blonde woman around 27 with a side braid and an oversized white sweatshirt",
    "a Black man around 38 with short dreadlocks and a cobalt blue denim jacket",
)
_LIGHTS = (
    "violet and pink sunset",
    "deep blue night with magenta and cyan neon signs without letters",
    "rainy night with neon reflections on wet surfaces",
    "golden and orange dusk with the first neon lights turning on",
    "pale pink and turquoise dawn",
)
_BACKDROPS = (
    "a skyline of neon towers in the distance",
    "a narrow street with shop awnings and glowing signs that are only shapes",
    "a river or harbour with an illuminated bridge",
    "rooftops with water tanks, cables and antennas",
    "a tree-lined boulevard with light trails from traffic",
    "a glass shopping arcade with plants and coloured lights",
    "hills with scattered neon houses and the city far below",
    "a close facade with lit windows, balconies and laundry",
)
_CAMERAS = (
    "low angle close to the product",
    "three-quarter view from slightly above",
    "eye-level side view with strong depth",
    "dynamic diagonal comic-panel angle",
    "frontal symmetrical view",
)

HOUSE_STYLE = (
    "Hand-drawn digital illustration in an urban comic book / anime style, exactly the same art style as the "
    "reference image: bold black ink outlines of varying width, cel shading with hard-edged shadows, black hatching "
    "and ink texture, glossy highlights, highly saturated colour. Futuristic neon city in the setting or seen through "
    "a window, terrace or street: purple, magenta and cyan glow with warm orange accents, and a subtle deep navy blue "
    "base in the shadows. It must clearly look drawn by a comic artist: NOT a photograph, NOT a 3D render, NOT a "
    "realistic painting. "
    "The reference is ONLY for the art style: do not copy its people, clothes, sofa, skyline, monorail, hanging "
    "lamp, composition or objects. "
)
_FRAMING = (
    "Wide landscape composition. The product is the clear protagonist, big and sharp. Keep the products, heads and "
    "hands fully inside the central 75% of the width and the central 80% of the height, with space above every "
    "head; only background near the edges, because the image is cropped. Correct anatomy, five fingers per hand, no duplicated or floating objects. "
    "Any person is a fictional adult, not a real or famous person. "
    "Every object is an unbranded generic design with clean plain surfaces. No text, letters, numbers, emblems, signs with writing, logos, brand names, watermarks, speech bubbles, panels or frames "
    "anywhere; screens show only abstract colours, simple shapes or scenery. "
)


def kind_of(url: str | None) -> str | None:
    """Variante de una portada nuestra, por el nombre del archivo (`portada-<variante>-…`)."""
    return next((kind for kind in KINDS if f"/portada-{kind}-" in (url or "")), None)


def is_old_cover(url: str | None) -> bool:
    """Portada que subió el publicador antes de las ilustradas (`portada-<id>.webp`)."""
    return "/blog-images/autopublish/" in (url or "") and kind_of(url) is None


def _pick(options: tuple[str, ...], slug: str, salt: str) -> str:
    return options[int(hashlib.sha256(f"{salt}:{slug}".encode()).hexdigest(), 16) % len(options)]


def scene_request(title: str, slug: str, context: str, kinds: tuple[str, ...], recent: tuple[str, ...]) -> str:
    """Petición a la IA de texto: una escena y su alt por variante."""
    rules = "\n".join(f"- {kind}: {_KIND_RULES[kind]}." for kind in kinds)
    avoid = "\n".join(f"- {alt}" for alt in recent)
    avoid = f"Portadas recientes del blog: no repitas su lugar, encuadre ni personaje.\n{avoid}\n\n" if avoid else ""
    shape = json.dumps({kind: {"scene": "…", "alt": "…"} for kind in kinds}, ensure_ascii=False)
    return (
        f"Artículo de un blog de tecnología: «{title}».\n{context[:1500]}\n\n"
        "Eres el director de arte del blog. Las portadas son ilustraciones de cómic urbano en una ciudad futurista "
        f"de neón. Describe {len(kinds)} portadas distintas para este artículo:\n{rules}\n\n"
        "Elige para cada una un lugar de uso creíble para ESTE producto y diferente entre ellas (escritorio, salón, "
        "cocina, dormitorio, terraza, garaje, jardín, calle, tren, aeropuerto, parque, gimnasio, montaña…); nada de "
        "ponerlo en un escritorio si no se usa ahí. El producto se usa como en la realidad (colocado, enchufado y "
        "orientado bien). Las fotos adjuntas, si las hay, son de los productos reales: dibújalos reconocibles describiendo "
        "su forma exacta, proporciones, colores, materiales, botones, puertos y piezas, pero como modelos sin marca. En cada escena "
        "nombra el tipo exacto de producto y lo que lo distingue de otros parecidos (un robot cortacésped va solo, sin "
        "manillar; unos auriculares gaming llevan micrófono). La ciudad de neón se ve de fondo o por una ventana, distinta en "
        f"cada una; en la primera: {_pick(_BACKDROPS, slug, 'fondo')}.\n"
        f"Luz: {_pick(_LIGHTS, slug, 'luz')} para la primera; varía las demás. "
        f"Encuadre de la primera: {_pick(_CAMERAS, slug, 'camara')}; otro distinto en las demás. "
        f"Si hay una persona en primer término, es {_pick(_PEOPLE, slug, 'persona')}.\n\n"
        f"{avoid}"
        f"Responde solo JSON con esta forma: {shape}. «scene»: en inglés, de tres a cinco frases concretas "
        "(lugar, forma física de cada producto con detalle, acción, encuadre, luz). No menciones marcas, modelos, logotipos "
        "ni textos, ni siquiera para decir que no están. «alt»: texto alternativo en "
        "español de lo que se ve, una frase de 80-140 caracteres, sin marcas y empezando por «Ilustración de»."
    )


def paint_prompt(scene: str) -> str:
    return f"{HOUSE_STYLE}{_FRAMING}Scene: {scene}"


def review_request(title: str, kinds: tuple[str, ...], recent_kinds: tuple[str, ...]) -> str:
    """Petición a la IA con visión: la mejor y cuáles no se pueden publicar."""
    listed = ", ".join(f"{number} = {kind}" for number, kind in enumerate(kinds, start=1))
    used = ", ".join(f"«{kind}»" for kind in recent_kinds if kind in kinds)
    variety = (
        f" Las portadas que salen al lado son de tipo {used}: elige otro tipo, salvo que no sea válido."
        if used else ""
    )
    return (
        f"Portadas candidatas para el artículo «{title}», en orden ({listed}). Revisa cada una. Recházala si: no "
        "parece una ilustración de cómic con línea de tinta (parece una foto o un render 3D), se lee algún texto, "
        "número o logotipo, el producto no es del tipo del artículo o no se reconoce, está cortado por el borde o "
        "tapado, flota o está deformado, o hay manos, caras u objetos mal dibujados. Entre las válidas elige la que "
        "mejor explica el artículo a primera vista en una tarjeta pequeña, con el producto protagonista."
        f"{variety} Responde solo JSON: {{\"best\": <número, o 0 si ninguna vale>, \"rejected\": "
        "{\"<número>\": \"<motivo breve>\"}}. «rejected» lleva todas las que no valen y solo esas: la elegida nunca está, "
        "y si «best» es 0 están todas."
    )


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
