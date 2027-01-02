"""Portada ilustrada con la API de imágenes de OpenAI, con el estilo de la cabecera
de la web (`domain/cover_style.py`).

Pasos: el modelo de texto mira las fotos de los productos y describe tres escenas y sus
alt; el de imagen las pinta con un recorte de la cabecera como referencia de estilo (sin
las fotos: con ellas copiaba los logotipos); el de texto las revisa y elige la mejor. Lo que
OpenAI rechaza o no pasa la revisión se repite una vez. Cada paso queda guardado en el
`CoverJob`, que también lleva la cuenta de los intentos: otra pasada sigue desde ahí. Si aun así no hay ninguna publicable, `CoverGenerationError` con el motivo (saneado); si la IA está caída,
`AIUnavailableError` y el publicador para la pasada.
"""

from __future__ import annotations

import base64
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

from app.modules.blog_autopublish.domain.cover_style import (
    paint_prompt,
    read_review,
    read_scene,
    review_request,
    scene_request,
)
from app.modules.blog_autopublish.domain.ports import (
    CoverBrief,
    CoverGenerationError,
    CoverSet,
    GeneratedCover,
    ServiceUnavailableError,
)
from app.modules.blog_autopublish.infrastructure.cover_job import CoverJob, CoverWorkspaceError
from app.modules.blog_autopublish.infrastructure.image_tools import crop_to_cover, preview_jpeg, to_cover_webp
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

    def generate(self, brief: CoverBrief, job: CoverJob) -> CoverSet:
        while (missing := job.missing()) or job.needs_review():
            if missing:
                before = job.spent()
                self._fill(brief, job, missing)
                if job.spent() == before and job.missing() == missing:
                    break  # ha fallado sin llegar a pedir nada: repetirlo daría lo mismo
            else:
                self._review(brief, job)
        if job.best is None:
            reason = "; ".join(dict.fromkeys(job.reasons)) or "intentos agotados"
            logger.warning("Portada de «%s» sin generar: %s", brief.title, reason)
            raise CoverGenerationError(reason)
        others = tuple(cover for kind, cover in job.covers.items() if kind != job.best)
        return CoverSet(best=job.covers[job.best], others=others, rejected=job.rejected)

    def _fill(self, brief: CoverBrief, job: CoverJob, missing: tuple[str, ...]) -> None:
        """Pinta a la vez las variantes que faltan."""
        try:
            reference = STYLE_REFERENCE.read_bytes()
        except OSError as exc:  # antes de gastar: sin ella no sale ninguna
            raise CoverWorkspaceError(f"no se puede leer {STYLE_REFERENCE.name} ({type(exc).__name__})") from exc
        try:
            self._scenes(brief, job, tuple(kind for kind in missing if kind not in job.scenes))
        except ServiceUnavailableError:
            raise
        except Exception as exc:
            job.bad_scenes += 1
            job.reasons.append(self._reason("la IA no describió la escena", exc))
            job.save()
            return

        def paint(kind: str) -> str | None:
            scene, alt = job.scenes[kind]
            try:
                image = self._paint(scene, kind, job, reference)
                job.add(GeneratedCover(kind, to_cover_webp(crop_to_cover(image)), alt))
            except ServiceUnavailableError:
                raise
            except Exception as exc:
                return self._reason("la API de imágenes no la generó", exc)
            return None

        with ThreadPoolExecutor(len(missing)) as pool:
            for kind, reason in zip(missing, pool.map(paint, missing)):
                if reason:
                    job.scenes.pop(kind)  # esa escena no sale: la próxima vez, otra
                    job.reasons.append(reason)
        job.save()

    def _reason(self, step: str, exc: Exception) -> str:
        """Motivo para el aviso y el log: tipo y mensaje recortado, nunca la traza
        ni la petición (lleva la clave en las cabeceras)."""
        reason = f"{step} ({type(exc).__name__}: {str(exc)[:160]})"
        return reason.replace(self._api_key, "***") if self._api_key else reason

    def _scenes(self, brief: CoverBrief, job: CoverJob, kinds: tuple[str, ...]) -> None:
        if not kinds:
            return
        request = scene_request(brief.title, brief.slug, brief.context, kinds, brief.recent_alts)
        photos = [_image_part(preview_jpeg(photo), "low") for photo in brief.photos[:MAX_PRODUCT_PHOTOS]]
        answer = self._chat.ask(self._text_model, [{"type": "text", "text": request}, *photos]) or {}
        scenes = {kind: read_scene(answer.get(kind)) for kind in kinds}
        if bad := [kind for kind, scene in scenes.items() if scene is None]:
            raise ValueError(f"respuesta sin escena o sin alt válidos para «{'», «'.join(bad)}»")
        job.scenes.update({kind: list(scene) for kind, scene in scenes.items()})
        job.save()

    def _review(self, brief: CoverBrief, job: CoverJob) -> None:
        """Elige la mejor; si ninguna se puede publicar, las aparta."""
        kinds = tuple(job.covers)
        content: list[dict] = [{"type": "text", "text": review_request(brief.title, kinds, brief.recent_kinds)}]
        content += [_image_part(preview_jpeg(cover.image), "high") for cover in job.covers.values()]
        review = read_review(self._chat.ask(self._text_model, content) or {}, kinds)
        if review is None:
            job.bad_reviews += 1
            job.reasons.append("la IA no dio una revisión válida")
            job.save()
            return
        job.best, job.rejected = review
        logger.info(
            "Revisión de portadas de «%s»: elegida %s; rechazadas %s", brief.title, job.best, list(job.rejected)
        )
        if job.best is None:
            job.reasons.append(f"ninguna superó la revisión ({'; '.join(dict.fromkeys(job.rejected.values()))[:200]})")
            job.discard_all()
        job.save()

    def _paint(self, scene: str, kind: str, job: CoverJob, reference: bytes) -> bytes:
        files = [("image[]", (STYLE_REFERENCE.name, reference, "image/jpeg"))]

        def send() -> requests.Response:
            job.spend(kind)
            return requests.post(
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
            )

        resp = post_openai(send, self._image_model, self._api_key, not_billed=lambda: job.refund(kind))
        if not resp.ok:
            # Lo único que cambia entre portadas es el texto: otro 400 falla con todas.
            if error_code(resp) not in _CONTENT_CODES:
                job.refund(kind)
                raise unavailable(self._image_model, describe(resp), self._api_key)
            raise ValueError(describe(resp))
        payload = resp.json()
        logger.info("Portada pintada con %s: %s", self._image_model, payload.get("usage"))
        return base64.b64decode(payload["data"][0]["b64_json"])
