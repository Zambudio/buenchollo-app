"""Herramienta manual del publicador automático del blog.

Uso (desde buenchollo-api/, con el .env cargado):

    # Autorizar Google Drive una vez (abre el navegador, imprime el refresh token)
    python scripts/blog_autopublish.py authorize-drive --client-id ... --client-secret ...

    # Montar un artículo de una carpeta local SIN tocar la BD ni Storage
    # (imágenes y documento en --out para revisarlos)
    python scripts/blog_autopublish.py build --folder "G:/Mi unidad/BLOG Buenchollo/Sin publicar/<carpeta>" --out ./tmp

    # Crear el post en la BD (borrador) y, opcionalmente, programarlo
    python scripts/blog_autopublish.py import --folder "<carpeta local>" [--schedule 2026-12-07T21:00]
    python scripts/blog_autopublish.py import --drive-folder-id <id> [--schedule ...]

    # Una pasada del job (la misma que hace el scheduler cada hora)
    python scripts/blog_autopublish.py run-job

    # Estado de las carpetas procesadas
    python scripts/blog_autopublish.py status
"""

from __future__ import annotations

import argparse
import asyncio
import http.server
import json
import secrets
import sys
import urllib.parse
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

import requests  # noqa: E402

import app.modules.users.domain.models  # noqa: E402,F401
from app.core.config import get_settings  # noqa: E402
from app.core.jobs import job_session  # noqa: E402
from app.modules.blog_autopublish.application.builder import Category  # noqa: E402
from app.modules.blog_autopublish.application.service import AutopublishService  # noqa: E402
from app.modules.blog_autopublish.domain.calendar import TIMEZONE  # noqa: E402
from app.modules.blog_autopublish.domain.ports import FolderRef  # noqa: E402
from app.modules.blog_autopublish.infrastructure import google_drive  # noqa: E402
from app.modules.blog_autopublish.infrastructure.factory import (  # noqa: E402
    build_builder,
    build_drive_source,
)
from app.modules.blog_autopublish.infrastructure.local_folder import LocalFolderSource  # noqa: E402


class _LocalImageStore:
    """Guarda las imágenes en disco (modo `build`, sin subir nada)."""

    def __init__(self, out: Path) -> None:
        self._out = out

    def upload(self, path: str, data: bytes, content_type: str) -> str:
        target = self._out / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return target.resolve().as_uri()


def _local_folder(path: str) -> tuple[LocalFolderSource, FolderRef]:
    folder = Path(path)
    if not folder.is_dir():
        sys.exit(f"No existe la carpeta {folder}")
    return LocalFolderSource(folder.parent), FolderRef(str(folder), folder.name, datetime.now(timezone.utc))


def _print_report(built) -> None:
    print(f"\n== {built.fields.get('title')}  (slug: {built.fields.get('slug')})")
    for product in built.products:
        state = "OK" if not product.problem else f"FALTA: {product.problem}"
        print(f"  - {product.name}: {product.asin or '—'} {state}")
        if product.amazon_title:
            print(f"      Amazon: {product.amazon_title[:100]}")
    for note in built.notes:
        print(f"  nota: {note}")
    for item in built.missing:
        print(f"  FALTA: {item}")
    print("  Completo" if built.complete else "  Incompleto: se quedaría en borrador")


async def _categories(settings) -> list[Category]:
    from app.modules.blog.infrastructure.repository import BlogCategoryRepository

    async with job_session(settings) as session:
        return [Category(c.id, c.name) for c in await BlogCategoryRepository(session).get_all_active()]


def cmd_build(args) -> None:
    settings = get_settings()
    source, folder = _local_folder(args.folder)
    out = Path(args.out)
    builder = build_builder(settings, source, store=_LocalImageStore(out))
    built = builder.build(folder, asyncio.run(_categories(settings)))
    out.mkdir(parents=True, exist_ok=True)
    (out / "post.json").write_text(json.dumps(built.fields, ensure_ascii=False, indent=2), encoding="utf-8")
    _print_report(built)
    print(f"\nDocumento y campos en {out / 'post.json'}")


def _parse_schedule(value: str | None) -> datetime | None:
    if not value:
        return None
    moment = datetime.fromisoformat(value)
    return moment if moment.tzinfo else moment.replace(tzinfo=TIMEZONE)


async def _import(args) -> None:
    settings = get_settings()
    if not settings.blog_autopublish_author_id:
        sys.exit("Falta BLOG_AUTOPUBLISH_AUTHOR_ID en el .env")
    if args.folder:
        source, folder = _local_folder(args.folder)
        record = False  # la carpeta local no es el id de Drive: no se registra
    else:
        source = build_drive_source(settings)
        folder = next((f for f in source.list_pending_folders() if f.id == args.drive_folder_id), None)
        if folder is None:
            sys.exit("Esa carpeta no está en «Sin publicar»")
        record = True
    async with job_session(settings) as session:
        service = AutopublishService(
            session, source, build_builder(settings, source), settings.blog_autopublish_author_id, record=record
        )
        result = await service.import_folder(folder, _parse_schedule(args.schedule))
        await session.commit()
    if result.built:
        _print_report(result.built)
    print(f"\nEstado: {result.status}  post: {result.post_id}  programado: {result.scheduled_for}")
    for item in result.missing:
        print(f"  FALTA: {item}")
    for note in result.notes:
        print(f"  nota: {note}")
    if result.post_id:
        print(f"Admin: {settings.public_site_url}/admin/blog/{result.post_id}")


async def _run_job() -> None:
    from app.modules.blog_autopublish.application.job import run_cycle

    settings = get_settings()
    source = build_drive_source(settings)
    async with job_session(settings) as session:
        service = AutopublishService(session, source, build_builder(settings, source), settings.blog_autopublish_author_id)
        print(await run_cycle(service, source, datetime.now(timezone.utc)))
        await session.commit()


async def _status() -> None:
    from app.modules.blog_autopublish.infrastructure.repository import DriveImportRepository

    async with job_session(get_settings()) as session:
        for record in await DriveImportRepository(session).list_recent():
            print(f"{record.updated_at:%Y-%m-%d %H:%M} {record.status:12} {record.folder_name}")
            for item in record.missing or []:
                print(f"    FALTA: {item}")


def cmd_authorize_drive(args) -> None:
    """Flujo OAuth «App de escritorio» con redirección a 127.0.0.1."""
    port = args.port
    redirect = f"http://127.0.0.1:{port}/"
    state = secrets.token_urlsafe(16)
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": args.client_id,
        "redirect_uri": redirect,
        "response_type": "code",
        "scope": google_drive.SCOPE,
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
    })
    received: dict[str, str] = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            query = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
            received.update(query)
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write("Listo. Ya puedes cerrar esta pestaña.".encode())

        def log_message(self, *_):
            pass

    print("Abre este enlace, entra con la cuenta de Google del blog y acepta:\n\n" + url + "\n")
    webbrowser.open(url)
    with http.server.HTTPServer(("127.0.0.1", port), Handler) as server:
        while "code" not in received and "error" not in received:
            server.handle_request()
    if received.get("state") != state or "code" not in received:
        sys.exit(f"Autorización cancelada o inválida: {received.get('error', 'state distinto')}")
    resp = requests.post(google_drive.TOKEN_URL, data={
        "code": received["code"],
        "client_id": args.client_id,
        "client_secret": args.client_secret,
        "redirect_uri": redirect,
        "grant_type": "authorization_code",
    }, timeout=20)
    resp.raise_for_status()
    refresh = resp.json().get("refresh_token")
    if not refresh:
        sys.exit("Google no devolvió refresh token; revoca el acceso en tu cuenta y repite.")
    print("\nAñade al .env del NAS (y no lo compartas):\n")
    print(f"GOOGLE_DRIVE_CLIENT_ID={args.client_id}")
    print("GOOGLE_DRIVE_CLIENT_SECRET=<el secreto del cliente>")
    print(f"GOOGLE_DRIVE_REFRESH_TOKEN={refresh}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    auth = sub.add_parser("authorize-drive")
    auth.add_argument("--client-id", required=True)
    auth.add_argument("--client-secret", required=True)
    auth.add_argument("--port", type=int, default=8765)

    build = sub.add_parser("build")
    build.add_argument("--folder", required=True)
    build.add_argument("--out", required=True)

    imp = sub.add_parser("import")
    target = imp.add_mutually_exclusive_group(required=True)
    target.add_argument("--folder")
    target.add_argument("--drive-folder-id")
    imp.add_argument("--schedule", help="Fecha de publicación (hora de Madrid si no lleva zona)")

    sub.add_parser("run-job")
    sub.add_parser("status")

    args = parser.parse_args()
    if args.command == "authorize-drive":
        cmd_authorize_drive(args)
    elif args.command == "build":
        cmd_build(args)
    elif args.command == "import":
        asyncio.run(_import(args))
    elif args.command == "run-job":
        asyncio.run(_run_job())
    else:
        asyncio.run(_status())


if __name__ == "__main__":
    main()
