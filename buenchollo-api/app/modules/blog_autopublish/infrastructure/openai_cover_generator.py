"""Portada ilustrada con la API de imágenes de OpenAI, con el estilo de la cabecera
de la web (`domain/cover_style.py`).

Pasos: el modelo de texto mira las fotos de los productos y describe tres escenas y sus
alt; el de imagen las pinta con un recorte de la cabecera como referencia de estilo (sin
las fotos: con ellas copiaba los logotipos); el de texto las revisa y elige la mejor. Lo que
OpenAI rechaza o no pasa la revisión se repite una vez. Si aun así no hay ninguna
publicable, `CoverGenerationError` con el motivo (saneado); si la IA está caída,
`AIUnavailableError` y el publicador para la pasada.
"""

from __future__ import annotations

import base64
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

from app.modules.blog_autopublish.domain.cover_style import KINDS, paint_prompt, review_request, scene_request
from app.modules.blog_autopublish.domain.ports import (
    AIUnavailableError,
    CoverBrief,
    CoverGenerationError,
    CoverSet,
    GeneratedCover,
)
from app.modules.blog_autopublish.infrastructure.image_tools import crop_to_cover, preview_jpeg
from app.modules.blog_autopublish.infrastructure.openai_chat import (
    OpenAIChat,
    describe,
    error_code,
    post_openai,
    unavailable,
)

logger = logging.getLogger(__name__)

_EDIT_URL = "https://api.openai.com/v1/images/edits"
# Recorte de la cabecera de la web (buenchollo-web/public/images/home-hero-neon.jpg).
STYLE_REFERENCE = Path(__file__).resolve().parents[3] / "assets" / "images" / "blog_cover_refs" / "cabecera-neon.jpg"
IMAGE_SIZE = "1536x864"  # 16:9: no hay que recortar nada
# Rechazos por el contenido de una portada concreta: no son una caída.
_CONTENT_CODES = {"moderation_blocked", "content_policy_violation"}
ATTEMPTS = 2
MAX_PRODUCT_PHOTOS = 4


def _image_part(jpeg: bytes, detail: str) -> dict:
    url = f"data:image/jpeg;base64,{base64.b64encode(jpeg).decode()}"
    return {"type": "image_url", "image_url": {"url": url, "detail": detail}}


class OpenAICoverGenerator:
    def __init__(
        self, api_key: str, image_model: str, text_model: str, quality: str = "medium", timeout: float = 300.0
    ) -> None:
        self._api_key = api_key
        self._image_model = image_model
        self._text_model = text_model
        self._quality = quality
        self._timeout = timeout
        self._chat = OpenAIChat(api_key, timeout)

    def generate(self, brief: CoverBrief) -> CoverSet:
        covers: dict[str, GeneratedCover] = {}
        reasons: list[str] = []
        best = None
        for _attempt in range(ATTEMPTS):
            if best is None:
                covers.clear()  # ninguna valía: se repiten todas
            self._fill(brief, covers, reasons)
            if covers:
                best = self._review(brief, list(covers.values()), reasons)
            if best is not None and len(covers) == len(KINDS):
                break
        if best is None:
            reason = "; ".join(dict.fromkeys(reasons)) or "sin motivo"
            logger.warning("Portada de «%s» sin generar: %s", brief.title, reason)
            raise CoverGenerationError(reason)
        return CoverSet(best=best, others=tuple(cover for cover in covers.values() if cover is not best))

    def _fill(self, brief: CoverBrief, covers: dict[str, GeneratedCover], reasons: list[str]) -> None:
        """Pinta a la vez las variantes que faltan."""
        missing = tuple(kind for kind in KINDS if kind not in covers)
        try:
            scenes = self._scenes(brief, missing)
        except AIUnavailableError:
            raise
        except Exception as exc:
            reasons.append(self._reason("la IA no describió la escena", exc))
            return

        def paint(kind: str) -> GeneratedCover | str:
            scene, alt = scenes[kind]
            try:
                return GeneratedCover(kind, crop_to_cover(self._paint(scene)), alt)
            except AIUnavailableError:
                raise
            except Exception as exc:
                return self._reason("la API de imágenes no la generó", exc)

        with ThreadPoolExecutor(len(missing)) as pool:
            for kind, result in zip(missing, pool.map(paint, missing)):
                if isinstance(result, str):
                    reasons.append(result)
                else:
                    covers[kind] = result

    def _reason(self, step: str, exc: Exception) -> str:
        """Motivo para el aviso y el log: tipo y mensaje recortado, nunca la traza
        ni la petición (lleva la clave en las cabeceras)."""
        reason = f"{step} ({type(exc).__name__}: {str(exc)[:160]})"
        return reason.replace(self._api_key, "***") if self._api_key else reason

    def _scenes(self, brief: CoverBrief, kinds: tuple[str, ...]) -> dict[str, tuple[str, str]]:
        request = scene_request(brief.title, brief.slug, brief.context, kinds, brief.recent_alts)
        photos = [_image_part(preview_jpeg(photo), "low") for photo in brief.photos[:MAX_PRODUCT_PHOTOS]]
        answer = self._chat.ask(self._text_model, [{"type": "text", "text": request}, *photos]) or {}
        scenes = {}
        for kind in kinds:
            item = answer.get(kind)
            scene, alt = (item.get("scene"), item.get("alt")) if isinstance(item, dict) else (None, None)
            if not (isinstance(scene, str) and scene.strip() and isinstance(alt, str) and alt.strip()):
                raise ValueError(f"respuesta sin escena o sin alt para «{kind}»")
            scenes[kind] = (scene.strip(), alt.strip())
        return scenes

    def _review(self, brief: CoverBrief, covers: list[GeneratedCover], reasons: list[str]) -> GeneratedCover | None:
        """La mejor, o `None` si ninguna se puede publicar."""
        content: list[dict] = [{
            "type": "text",
            "text": review_request(brief.title, tuple(cover.kind for cover in covers), brief.recent_kinds),
        }]
        content += [_image_part(preview_jpeg(cover.image), "high") for cover in covers]
        answer = self._chat.ask(self._text_model, content) or {}
        best, rejected = answer.get("best"), answer.get("rejected")
        logger.info("Revisión de portadas de «%s»: %s", brief.title, answer)
        if isinstance(best, int) and 1 <= best <= len(covers):
            return covers[best - 1]
        detail = "; ".join(str(value) for value in rejected.values())[:200] if isinstance(rejected, dict) else ""
        reasons.append(f"ninguna superó la revisión ({detail or 'respuesta ilegible de la IA'})")
        return None

    def _paint(self, scene: str) -> bytes:
        files = [("image[]", (STYLE_REFERENCE.name, STYLE_REFERENCE.read_bytes(), "image/jpeg"))]
        resp = post_openai(
            lambda: requests.post(
                _EDIT_URL,
                headers={"Authorization": f"Bearer {self._api_key}"},
                data={
                    "model": self._image_model,
                    "prompt": paint_prompt(scene),
                    "size": IMAGE_SIZE,
                    "quality": self._quality,
                    "n": "1",
                },
                files=files,
                timeout=self._timeout,
            ),
            self._image_model,
            self._api_key,
        )
        if not resp.ok:
            # Lo único que cambia entre portadas es el texto: otro 400 falla con todas.
            if error_code(resp) not in _CONTENT_CODES:
                raise unavailable(self._image_model, describe(resp), self._api_key)
            raise ValueError(describe(resp))
        payload = resp.json()
        logger.info("Portada pintada con %s: %s", self._image_model, payload.get("usage"))
        return base64.b64decode(payload["data"][0]["b64_json"])
