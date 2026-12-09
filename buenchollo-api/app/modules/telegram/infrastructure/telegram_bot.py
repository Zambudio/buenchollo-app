"""Cliente de la Bot API de Telegram: envío de mensajes y fotos a canales."""

import json
import logging
import time
from http.client import RemoteDisconnected
from typing import Any
from urllib.parse import urljoin, urlparse

import requests
from urllib3.exceptions import NewConnectionError

from app.core.ssrf import resolves_to_private_ip

logger = logging.getLogger(__name__)

_BASE = "https://api.telegram.org/bot{token}/{method}"

# Límite de Telegram para fotos subidas por multipart.
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_IMAGE_REDIRECTS = 3

# Reintentos de envíos que fallan por un problema transitorio.
TRANSIENT_RETRY_SECONDS = 2.0
MAX_RETRY_AFTER_SECONDS = 10.0

# Tiempos (conexión, lectura) del envío de la tarjeta y de la descarga de fotos:
# conexión corta, porque un fallo de conexión se reintenta y el worker de
# programaciones publica de uno en uno.
SEND_PHOTO_TIMEOUT = (5, 25)
DOWNLOAD_TIMEOUT = (5, 10)
# Con un plazo (`deadline`), no se empieza una petición con menos margen que este.
MIN_REQUEST_SECONDS = 1.0

# ¿Se reintenta la tarjeta tras una conexión reiniciada (`ConnectionResetError`)
# o una tubería rota (`BrokenPipeError`)? Normalmente la subida se cortó antes de
# que Telegram la recibiera entera (el caso real del 2026-12-09), pero no está
# garantizado. True: se reintenta; False: entrega dudosa (ni reintento ni foto
# original). Único sitio donde se decide.
RESET_IS_RETRYABLE = True


def _causes(exc: BaseException) -> list[BaseException]:
    """La excepción y las que envuelve: `requests` guarda la causa real
    (p. ej. `ConnectionResetError`) dentro de las de urllib3."""
    seen: list[BaseException] = []
    pending = [exc]
    while pending:
        current = pending.pop()
        if current in seen:
            continue
        seen.append(current)
        nested = [current.__cause__, current.__context__, getattr(current, "reason", None), *current.args]
        pending.extend(e for e in nested if isinstance(e, BaseException))
    return seen


def _timeout_until(deadline: float | None, default: tuple[float, float]) -> tuple[float, float] | None:
    """(conexión, lectura) que caben antes de `deadline` (instante de
    `time.monotonic()`), sin pasar de `default`; None si no queda margen."""
    if deadline is None:
        return default
    remaining = deadline - time.monotonic()
    if remaining < MIN_REQUEST_SECONDS:
        return None
    connect = min(default[0], remaining / 2)
    return connect, min(default[1], remaining - connect)


def _never_sent(exc: BaseException) -> bool:
    """True solo si es seguro que la petición no llegó a Telegram: no se pudo
    conectar (tiempo de conexión, DNS, conexión rechazada) o, si
    `RESET_IS_RETRYABLE`, la conexión se reinició o se rompió. Cualquier otro
    error (respuesta cortada, cierre sin respuesta, transporte desconocido)
    deja la entrega en duda."""
    causes = _causes(exc)
    doubtful = (requests.exceptions.ReadTimeout, requests.exceptions.ChunkedEncodingError, RemoteDisconnected)
    if any(isinstance(c, doubtful) for c in causes):
        return False
    if any(isinstance(c, (requests.exceptions.ConnectTimeout, NewConnectionError)) for c in causes):
        return True
    return RESET_IS_RETRYABLE and any(isinstance(c, (ConnectionResetError, BrokenPipeError)) for c in causes)


class TelegramBot:
    def __init__(self, token: str, default_chat_id: str = "") -> None:
        self._token = token
        self._default_chat_id = default_chat_id
        self.last_error: str | None = None
        # message_id del último envío correcto (para registrar la publicación).
        self.last_message_id: int | None = None

    def _url(self, method: str) -> str:
        return _BASE.format(token=self._token, method=method)

    def _redact(self, value: object) -> str:
        """Texto de un error sin el token del bot.

        Las excepciones de `requests` incluyen la URL de la petición
        (`.../bot<TOKEN>/sendMessage`): nunca deben llegar a logs, Sentry ni
        a `last_error` (que se devuelve al panel admin) con el token dentro.
        """
        text = str(value)
        return text.replace(self._token, "<token>") if self._token else text

    def _resolve_chat(self, chat_id: str | None) -> str:
        resolved = chat_id or self._default_chat_id
        if not resolved:
            raise ValueError("chat_id no especificado y no hay canal por defecto configurado.")
        return resolved

    @staticmethod
    def _message_id(resp) -> int | None:
        try:
            return int(resp.json()["result"]["message_id"])
        except Exception:
            return None

    @staticmethod
    def _extract_error(resp: requests.Response) -> str:
        try:
            data = resp.json()
            desc = data.get("description")
            if desc:
                return f"Telegram error {resp.status_code}: {desc}"
        except ValueError:
            pass  # cuerpo no JSON: se devuelve el texto en bruto
        return f"HTTP {resp.status_code}: {resp.text[:200]}"

    @staticmethod
    def _is_downloadable(url: str) -> bool:
        parsed = urlparse(url)
        return parsed.scheme in ("http", "https") and bool(parsed.hostname) and not resolves_to_private_ip(url)

    @classmethod
    def _download_image(cls, url: str, deadline: float | None = None) -> tuple[bytes, str] | None:
        """Descarga la imagen con cabeceras de navegador para subirla como binario a Telegram.
        Evita que Telegram falle con 'failed to get HTTP URL content' en CDNs con protección.

        Defensa SSRF: cada salto de redirección se valida (sin IPs internas) y la
        descarga se corta al superar el límite de Telegram. Si no se puede, el
        caller cae al envío por URL, que descarga Telegram desde sus servidores.

        Las cookies que pone un salto se envían en el siguiente: algunas CDN
        (Coolmod) redirigen a la misma URL para fijar una cookie y, sin ella,
        entran en bucle.

        Con `deadline` (instante de `time.monotonic()`), cada petición usa el
        tiempo que quede y la descarga se abandona al llegar al plazo.
        """
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
            ),
            "Accept": "image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8",
        }
        current = url
        cookies = requests.cookies.RequestsCookieJar()
        try:
            for _ in range(MAX_IMAGE_REDIRECTS + 1):
                if not cls._is_downloadable(current):
                    logger.info("Imagen para Telegram rechazada: destino no permitido")
                    return None
                timeout = _timeout_until(deadline, DOWNLOAD_TIMEOUT)
                if timeout is None:
                    logger.info("Imagen para Telegram: sin tiempo para descargarla")
                    return None
                with requests.get(
                    current, headers=headers, timeout=timeout, stream=True, allow_redirects=False,
                    cookies=cookies,
                ) as resp:
                    if resp.is_redirect:
                        target = urljoin(current, resp.headers.get("location", ""))
                        # Las cookies solo acompañan a saltos dentro del mismo host.
                        if urlparse(target).hostname == urlparse(current).hostname:
                            cookies.update(resp.cookies)
                        else:
                            cookies = requests.cookies.RequestsCookieJar()
                        current = target
                        continue
                    if not resp.ok:
                        return None
                    content = bytearray()
                    for chunk in resp.iter_content(64 * 1024):
                        content.extend(chunk)
                        if len(content) > MAX_IMAGE_BYTES:
                            logger.info("Imagen para Telegram demasiado grande; se envía por URL")
                            return None
                        if deadline is not None and time.monotonic() >= deadline:
                            logger.info("Imagen para Telegram: plazo de descarga agotado")
                            return None
                    if not content:
                        return None
                    content_type = resp.headers.get("content-type", "image/jpeg").split(";")[0].strip()
                    return bytes(content), content_type
        except Exception as exc:
            logger.info("No se pudo pre-descargar la imagen %s para Telegram: %s", url, exc)
        return None

    def _send_photo(
        self,
        chat: str,
        image_url: str,
        caption: str,
        entities: list[dict] | None = None,
        parse_mode: str | None = None,
    ) -> bool:
        """Envía una foto a Telegram priorizando upload binario multipart (resiliente a bloqueos de CDN)."""
        self.last_error = None

        # 1. Intentar descargar y enviar como multipart/form-data (upload directo)
        downloaded = self._download_image(image_url)
        if downloaded:
            content, content_type = downloaded
            ext = "jpg"
            if "png" in content_type:
                ext = "png"
            elif "webp" in content_type:
                ext = "webp"

            data: dict[str, Any] = {"chat_id": chat, "caption": caption}
            if entities is not None:
                data["caption_entities"] = json.dumps(entities)
            elif parse_mode:
                data["parse_mode"] = parse_mode

            files = {"photo": (f"image.{ext}", content, content_type)}
            try:
                resp = requests.post(self._url("sendPhoto"), data=data, files=files, timeout=30)
                if resp.ok:
                    self.last_message_id = self._message_id(resp)
                    return True
                self.last_error = self._extract_error(resp)
                logger.warning("Telegram sendPhoto con archivo multipart falló: %s", self.last_error)
            except Exception as exc:
                self.last_error = f"Excepción en envío multipart: {self._redact(exc)}"
                logger.warning("Excepción en Telegram sendPhoto multipart: %s", self.last_error)

        # 2. Fallback: enviar la URL directamente a la Bot API
        try:
            payload: dict[str, Any] = {
                "chat_id": chat,
                "photo": image_url,
                "caption": caption,
            }
            if entities is not None:
                payload["caption_entities"] = entities
            elif parse_mode:
                payload["parse_mode"] = parse_mode

            resp = requests.post(self._url("sendPhoto"), json=payload, timeout=25)
            if resp.ok:
                self.last_error = None
                self.last_message_id = self._message_id(resp)
                return True
            self.last_error = self._extract_error(resp)
            logger.error("Telegram sendPhoto con URL falló: %s", self.last_error)
            return False
        except Exception as exc:
            self.last_error = f"Excepción en envío por URL: {self._redact(exc)}"
            logger.error("Telegram sendPhoto con URL falló: %s", self.last_error)
            return False

    def download_image(self, url: str, deadline: float | None = None) -> bytes | None:
        """Descarga una imagen con las mismas defensas que los envíos (SSRF,
        tamaño); con `deadline`, sin pasar de ese instante de `time.monotonic()`."""
        downloaded = self._download_image(url, deadline)
        return downloaded[0] if downloaded else None

    def send_photo_bytes(
        self,
        content: bytes,
        chat_id: str | None = None,
        caption: str = "",
        entities: list[dict] | None = None,
        deadline: float | None = None,
    ) -> bool:
        """Envía una imagen generada en memoria (p. ej. el collage del resumen
        semanal), con pie de foto y entidades (emojis premium, negrita, enlaces).
        Con `deadline` (instante de `time.monotonic()`), la petición usa el tiempo
        que quede y, si no queda margen, no se envía (False, sin reintento)."""
        self.last_error = None
        self.last_message_id = None
        # True si la foto pudo llegar aunque no haya confirmación (tiempo de
        # lectura agotado, respuesta cortada, cierre sin respuesta, 5xx o un
        # error de transporte desconocido): quien llama no debe reenviarla ni
        # publicar otra foto.
        self.last_delivery_unknown = False
        # Segundos a esperar antes de reintentar si es seguro que no llegó nada
        # (sin conexión, 429 con `retry_after`; ver `RESET_IS_RETRYABLE`); None
        # si no tiene sentido reintentar.
        self.last_retry_after = None
        chat = self._resolve_chat(chat_id)
        data: dict[str, Any] = {"chat_id": chat, "caption": caption}
        if entities:
            data["caption_entities"] = json.dumps(entities)
        timeout = _timeout_until(deadline, SEND_PHOTO_TIMEOUT)
        if timeout is None:
            self.last_error = "Sin tiempo para enviar la imagen"
            logger.info("Telegram sendPhoto (imagen generada) no enviado: plazo agotado")
            return False
        try:
            resp = requests.post(
                self._url("sendPhoto"),
                data=data,
                files={"photo": ("collage.jpg", content, "image/jpeg")},
                timeout=timeout,
            )
            if resp.ok:
                self.last_message_id = self._message_id(resp)
                return True
            self.last_error = self._extract_error(resp)
            # 5xx: Telegram pudo procesarla antes de fallar. 429 y 4xx: rechazo explícito.
            self.last_delivery_unknown = resp.status_code >= 500
            self.last_retry_after = self._retry_after(resp)
            logger.error("Telegram sendPhoto (imagen generada) falló: %s", self.last_error)
            return False
        except Exception as exc:
            self.last_error = self._redact(exc)
            if _never_sent(exc):
                self.last_retry_after = TRANSIENT_RETRY_SECONDS
            else:
                self.last_delivery_unknown = True
            logger.error("Telegram sendPhoto (imagen generada) falló: %s", self.last_error)
            return False

    @staticmethod
    def _retry_after(resp: requests.Response) -> float | None:
        """Espera antes de reintentar un 429, según su `retry_after` (si no es
        excesivo); None con cualquier otra respuesta."""
        if resp.status_code != 429:
            return None
        try:
            wait = float(resp.json()["parameters"]["retry_after"])
        except Exception:
            return TRANSIENT_RETRY_SECONDS
        return wait if wait <= MAX_RETRY_AFTER_SECONDS else None

    # ── Envío de post formateado (panel Telegram) ──────────────────────────────

    def send_preformatted(
        self,
        text: str,
        entities: list[dict],
        image_url: str | None = None,
        chat_id: str | None = None,
    ) -> bool:
        """
        Envía un mensaje pre-formateado con Custom Emojis Premium vía entities.
        Si se proporciona image_url, usa sendPhoto con caption; si no, sendMessage.
        """
        self.last_error = None
        self.last_message_id = None
        chat = self._resolve_chat(chat_id)
        if image_url:
            return self._send_photo(chat=chat, image_url=image_url, caption=text, entities=entities)

        try:
            resp = requests.post(
                self._url("sendMessage"),
                json={
                    "chat_id": chat,
                    "text": text,
                    "entities": entities,
                    "disable_web_page_preview": False,
                },
                timeout=20,
            )
            if resp.ok:
                self.last_message_id = self._message_id(resp)
                return True
            self.last_error = self._extract_error(resp)
            logger.error("Telegram sendMessage falló: %s", self.last_error)
            return False
        except Exception as exc:
            self.last_error = self._redact(exc)
            logger.error("Telegram send_preformatted falló: %s", self.last_error)
            return False

    # ── Envío rápido (checkbox "publicar al guardar") ─────────────────────────

    def send_deal(
        self,
        title: str,
        current_price: float,
        affiliate_url: str,
        previous_price: float | None = None,
        discount_percentage: int | None = None,
        short_description: str | None = None,
        image_url: str | None = None,
        public_url: str | None = None,
        chat_id: str | None = None,
    ) -> bool:
        """Envío rápido en MarkdownV2 para el checkbox de 'publicar al guardar'."""
        self.last_error = None
        chat = self._resolve_chat(chat_id)

        price_line = f"💰 *{current_price}€*"
        if previous_price:
            price_line += f" ~~{previous_price}€~~"
        if discount_percentage:
            price_line += f" (\\-{discount_percentage}%)"

        lines = [f"🔥 *{self._escape(title)}*", "", price_line]
        if short_description:
            lines += ["", f"_{self._escape(short_description)}_"]

        link = public_url or affiliate_url
        lines += ["", f"[Ver chollo]({link})"]
        caption = "\n".join(lines)

        if image_url:
            return self._send_photo(chat=chat, image_url=image_url, caption=caption, parse_mode="MarkdownV2")

        try:
            resp = requests.post(
                self._url("sendMessage"),
                json={"chat_id": chat, "text": caption, "parse_mode": "MarkdownV2"},
                timeout=10,
            )
            if resp.ok:
                return True
            self.last_error = self._extract_error(resp)
            logger.error("Telegram send_deal sendMessage falló: %s", self.last_error)
            return False
        except Exception as exc:
            self.last_error = self._redact(exc)
            logger.error("Telegram send_deal falló: %s", self.last_error)
            return False

    def send_admin_notification(self, text: str, chat_id: str | None = None) -> bool:
        chat = self._resolve_chat(chat_id)
        try:
            resp = requests.post(
                self._url("sendMessage"),
                json={"chat_id": chat, "text": text, "disable_web_page_preview": True},
                timeout=10,
            )
            resp.raise_for_status()
            return True
        except Exception as exc:
            logger.error("Telegram send_admin_notification falló: %s", self._redact(exc))
            return False

    @staticmethod
    def _escape(text: str) -> str:
        """Escapa caracteres reservados de MarkdownV2."""
        for ch in r"_*[]()~`>#+-=|{}.!\\":
            text = text.replace(ch, f"\\{ch}")
        return text
