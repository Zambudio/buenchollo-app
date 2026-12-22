"""Portada generada con la API de imágenes de OpenAI cuando la carpeta no trae
ninguna foto. Mismo estilo que las portadas del blog: foto de producto realista,
fondo oscuro y luz azul/cian. Dos portadas publicadas van como referencia de
estilo (endpoint de edición).

Pasos: el modelo de texto barato describe la escena y escribe el alt; el modelo
de imagen la pinta. Si falla solo esta portada, `CoverGenerationError` con el
motivo (saneado) y el artículo se queda en borrador con aviso; si la IA está
caída, `AIUnavailableError` y el publicador para la pasada.
"""

from __future__ import annotations

import base64
import logging
from pathlib import Path

import requests

from app.modules.blog_autopublish.domain.ports import AIUnavailableError, CoverGenerationError, GeneratedCover
from app.modules.blog_autopublish.infrastructure.image_tools import crop_to_cover
from app.modules.blog_autopublish.infrastructure.openai_chat import (
    OpenAIChat,
    describe,
    error_code,
    post_openai,
    unavailable,
)

logger = logging.getLogger(__name__)

_EDIT_URL = "https://api.openai.com/v1/images/edits"
_REFERENCES = sorted((Path(__file__).resolve().parents[3] / "assets" / "images" / "blog_cover_refs").glob("*.jpg"))
# 3:2 es el formato apaisado de la API; se recorta a 16:9 después.
IMAGE_SIZE = "1536x1024"
# Rechazos por el contenido de una portada concreta: no son una caída.
_CONTENT_CODES = {"moderation_blocked", "content_policy_violation"}

HOUSE_STYLE = (
    "Photorealistic product photograph for a tech blog cover, 16:9 landscape composition. "
    "Same visual style as the reference images: dark moody scene, ambient blue and cyan lighting, "
    "subtle blue LED glow, soft reflections, shallow depth of field, premium studio look. "
    "Products placed on a dark desk or in a coherent realistic setting. "
    "No text, no letters, no numbers, no logos, no real brand names, no watermarks, no recognizable people. "
    "Use the reference images only for style, lighting and colour, not for their content. Subject: "
)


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

    def generate(self, title: str, context: str) -> GeneratedCover:
        try:
            subject, alt = self._scene(title, context)
        except AIUnavailableError:
            raise
        except Exception as exc:
            raise self._failure("la IA no describió la escena", title, exc) from None
        try:
            image = crop_to_cover(self._paint(subject))
        except AIUnavailableError:
            raise
        except Exception as exc:
            raise self._failure("la API de imágenes no la generó", title, exc) from None
        return GeneratedCover(image=image, alt=alt)

    def _failure(self, step: str, title: str, exc: Exception) -> CoverGenerationError:
        """Motivo para el aviso y el log: tipo y mensaje recortado, nunca la traza
        ni la petición (lleva la clave en las cabeceras)."""
        reason = f"{step} ({type(exc).__name__}: {str(exc)[:160]})"
        if self._api_key:
            reason = reason.replace(self._api_key, "***")
        logger.warning("Portada de «%s» sin generar: %s", title, reason)
        return CoverGenerationError(reason)

    def _scene(self, title: str, context: str) -> tuple[str, str]:
        answer = self._chat.ask(
            self._text_model,
            (
                f"Artículo de un blog de tecnología: «{title}».\n{context[:1500]}\n\n"
                "Describe la foto de portada: 2-4 productos genéricos del tipo del artículo (sin "
                "marcas ni modelos reales) en una escena realista y coherente con su uso, "
                "normalmente sobre un escritorio oscuro. Sin personas ni texto. Responde solo "
                "JSON: {\"subject\": \"<la escena en inglés, una o dos frases>\", "
                "\"alt\": \"<texto alternativo en español que describe solo lo que se ve en "
                "esa foto, una frase de 80-140 caracteres, sin marcas y sin palabras como "
                "«genérico»>\"}."
            ),
        ) or {}
        subject, alt = answer.get("subject"), answer.get("alt")
        if not (isinstance(subject, str) and subject.strip() and isinstance(alt, str) and alt.strip()):
            raise ValueError("respuesta sin escena o sin alt")
        return subject.strip(), alt.strip()

    def _paint(self, subject: str) -> bytes:
        files = [("image[]", (ref.name, ref.read_bytes(), "image/jpeg")) for ref in _REFERENCES]
        resp = post_openai(
            lambda: requests.post(
                _EDIT_URL,
                headers={"Authorization": f"Bearer {self._api_key}"},
                data={
                    "model": self._image_model,
                    "prompt": HOUSE_STYLE + subject,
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
        return base64.b64decode(resp.json()["data"][0]["b64_json"])
