"""Portada generada con la API de imágenes de OpenAI cuando la carpeta no trae
ninguna foto. Mismo estilo que las portadas del blog: foto de producto realista,
fondo oscuro y luz azul/cian. Dos portadas publicadas van como referencia de
estilo (endpoint de edición).

Pasos: el modelo de texto barato describe la escena y escribe el alt; el modelo
de imagen la pinta. Cualquier fallo lanza `CoverGenerationError` con el motivo
(saneado) y el artículo se queda en borrador con aviso.
"""

from __future__ import annotations

import base64
import json
import logging
from pathlib import Path

import requests

from app.modules.blog_autopublish.domain.ports import CoverGenerationError, GeneratedCover
from app.modules.blog_autopublish.infrastructure.image_tools import crop_to_cover

logger = logging.getLogger(__name__)

_CHAT_URL = "https://api.openai.com/v1/chat/completions"
_EDIT_URL = "https://api.openai.com/v1/images/edits"
_REFERENCES = sorted((Path(__file__).resolve().parents[3] / "assets" / "images" / "blog_cover_refs").glob("*.jpg"))
# 3:2 es el formato apaisado de la API; se recorta a 16:9 después.
IMAGE_SIZE = "1536x1024"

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

    def generate(self, title: str, context: str) -> GeneratedCover:
        try:
            subject, alt = self._scene(title, context)
        except Exception as exc:
            raise self._failure("la IA no describió la escena", title, exc) from None
        try:
            image = crop_to_cover(self._paint(subject))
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
        resp = requests.post(
            _CHAT_URL,
            headers={"Authorization": f"Bearer {self._api_key}"},
            json={
                "model": self._text_model,
                "reasoning_effort": "low",
                "response_format": {"type": "json_object"},
                "messages": [{"role": "user", "content": (
                    f"Artículo de un blog de tecnología: «{title}».\n{context[:1500]}\n\n"
                    "Describe la foto de portada: 2-4 productos genéricos del tipo del artículo (sin "
                    "marcas ni modelos reales) en una escena realista y coherente con su uso, "
                    "normalmente sobre un escritorio oscuro. Sin personas ni texto. Responde solo "
                    "JSON: {\"subject\": \"<la escena en inglés, una o dos frases>\", "
                    "\"alt\": \"<texto alternativo en español que describe solo lo que se ve en "
                    "esa foto, una frase de 80-140 caracteres, sin marcas y sin palabras como "
                    "«genérico»>\"}."
                )}],
            },
            timeout=self._timeout,
        )
        resp.raise_for_status()
        answer = json.loads(resp.json()["choices"][0]["message"]["content"])
        subject, alt = answer.get("subject"), answer.get("alt")
        if not (isinstance(subject, str) and subject.strip() and isinstance(alt, str) and alt.strip()):
            raise ValueError("respuesta sin escena o sin alt")
        return subject.strip(), alt.strip()

    def _paint(self, subject: str) -> bytes:
        files = [("image[]", (ref.name, ref.read_bytes(), "image/jpeg")) for ref in _REFERENCES]
        resp = requests.post(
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
        )
        resp.raise_for_status()
        return base64.b64decode(resp.json()["data"][0]["b64_json"])
