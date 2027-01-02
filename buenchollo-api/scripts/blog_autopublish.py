"""Herramienta manual del publicador automático del blog.

Uso (desde buenchollo-api/, con el .env cargado):

    # Autorizar Google Drive una vez (abre el navegador) y guardar las tres
    # credenciales en el .env del NAS sin mostrarlas (guía: docs/guides/BLOG-DRIVE-OAUTH.md)
    python scripts/blog_autopublish.py authorize-drive --client-file client_secret_XXX.json --write-env "<ruta del .env>"

    # Montar un artículo de una carpeta local SIN tocar la BD ni Storage
    # (imágenes y documento en --out para revisarlos)
    python scripts/blog_autopublish.py build --folder "G:/Mi unidad/BLOG Buenchollo/Sin publicar/<carpeta>" --out ./tmp

    # Crear el post en la BD (borrador) y, opcionalmente, programarlo
    python scripts/blog_autopublish.py import --folder "<carpeta local>" [--schedule 2026-12-07T21:00]
    python scripts/blog_autopublish.py import --drive-folder-id <id> [--schedule ...]

    # Una pasada del job (la misma que hace el scheduler cada hora)
    python scripts/blog_autopublish.py run-job

    # Devolver a la cola borradores sin editar (copia previa en --backup-dir)
    python scripts/blog_autopublish.py requeue --drive-folder-id <id> [<id> ...] --backup-dir backups/<nombre> [--dry-run]

    # Deshacer un requeue a partir de sus copias
    python scripts/blog_autopublish.py restore --backup backups/<nombre>/<copia>.json [...]

    # Rehacer recortes malos de artículos publicados y programados: simular (deja las
    # fotos en la carpeta para revisarlas), aplicar lo revisado y deshacer
    python scripts/blog_autopublish.py recut --dir backups/<nombre> --dry-run [--slug <slug> ...] [--include <ASIN> ...]
    python scripts/blog_autopublish.py recut --dir backups/<nombre> [--skip <ASIN> ...]
    python scripts/blog_autopublish.py recut --dir backups/<nombre> --undo

    # Cambiar las portadas publicadas por ilustradas: generar (deja revision.html en la
    # carpeta), publicar lo revisado y volver a la portada anterior
    python scripts/blog_autopublish.py covers --dir backups/<nombre> --dry-run [--limit N] [--again | --slug <slug> ...]
    python scripts/blog_autopublish.py covers --dir backups/<nombre> [--skip <slug> ...] [--choose <slug>=uso ...]
    python scripts/blog_autopublish.py covers --dir backups/<nombre> --undo [--slug <slug> ...]

    # Estado de las carpetas procesadas
    python scripts/blog_autopublish.py status
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import http.server
import json
import logging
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
from app.core.bootstrap import register_subscribers  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.jobs import job_session  # noqa: E402
from app.modules.blog_autopublish.application.builder import Category  # noqa: E402
from app.modules.blog_autopublish.application.service import AutopublishService  # noqa: E402
from app.modules.blog_autopublish.domain.calendar import TIMEZONE  # noqa: E402
from app.modules.blog_autopublish.domain.ports import FolderRef  # noqa: E402
from app.modules.blog_autopublish.infrastructure import google_drive  # noqa: E402
from app.modules.blog_autopublish.infrastructure.env_file import write_env  # noqa: E402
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
    builder = build_builder(settings, source, store=_LocalImageStore(out), cover_dir=out / "portadas")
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


async def _requeue(args) -> int:
    from app.modules.blog_autopublish.application.requeue import each, requeue
    from app.modules.blog_autopublish.infrastructure.cover_job import allow_retry
    from app.modules.blog_autopublish.infrastructure.factory import COVER_DIR

    async with job_session(get_settings()) as session:
        outcomes = await each(
            args.drive_folder_id,
            lambda folder_id: requeue(
                session, folder_id, Path(args.backup_dir), dry_run=args.dry_run,
                allow_retry=lambda folder: allow_retry(COVER_DIR, folder),
            ),
            session,
        )
    return _print_outcomes(outcomes, "se puede devolver a la cola" if args.dry_run else "vuelve a la cola")


async def _restore(args) -> int:
    from app.modules.blog_autopublish.application.requeue import each, restore

    async with job_session(get_settings()) as session:
        outcomes = await each([Path(path) for path in args.backup], lambda path: restore(session, path), session)
    return _print_outcomes(outcomes, "restaurado")


async def _recut(args) -> int:
    from app.modules.blog_autopublish.application import recut
    from app.modules.blog_autopublish.domain.ports import CutoutUnavailableError
    from app.modules.blog_autopublish.infrastructure.amazon_catalog import AmazonCatalog
    from app.modules.blog_autopublish.infrastructure.factory import build_image_downloader, build_image_store
    from app.modules.blog_autopublish.infrastructure.rembg_client import RembgClient

    settings, directory = get_settings(), Path(args.dir)
    async with job_session(settings) as session:
        if args.dry_run:
            try:
                items = await recut.plan(
                    session, AmazonCatalog(settings), RembgClient(settings.rembg_url), build_image_downloader(settings), directory,
                    slugs=args.slug, include=args.include,
                )
            except CutoutUnavailableError as exc:
                print(f"El quitafondos no funciona ({exc}). Lo hecho está guardado: repite el comando para seguir.")
                return 1
            for item in items:
                print(f"{'CAMBIA' if item.folder else '      '} {item.slug} | {item.name} ({item.asin}): {item.method}")
            print(f"\n{sum(bool(i.folder) for i in items)} de {len(items)} cambiarían. Revisa las fotos en {directory}")
            return 1 if any(i.method.startswith("error") for i in items) else 0
        if args.undo:
            report = await recut.undo(session, directory)
        else:
            report = await recut.apply(session, build_image_store(settings), directory, skip=args.skip)
    print("\n".join(report) or "Nada que hacer")
    return 0


async def _covers(args) -> int:
    from app.modules.blog_autopublish.application import cover_refresh
    from app.modules.blog_autopublish.domain.ports import ServiceUnavailableError

    try:
        return await _run_covers(args, cover_refresh)
    except ServiceUnavailableError as exc:
        print(f"Parado: {exc.what} no funciona ({exc}). Lo hecho está guardado: repite el comando para seguir.")
    except (ValueError, FileNotFoundError) as exc:
        print(f"No se ha hecho nada: {exc}")
    return 1


async def _run_covers(args, cover_refresh) -> int:
    from app.modules.blog_autopublish.infrastructure.factory import (
        build_cover_generator,
        build_image_downloader,
        build_image_store,
    )

    settings, directory = get_settings(), Path(args.dir)
    async with job_session(settings) as session:
        if args.dry_run:
            generator = build_cover_generator(settings)
            if generator is None:
                sys.exit("Falta OPENAI_API_KEY en el .env")
            items = await cover_refresh.plan(
                session, generator, build_image_downloader(settings), directory,
                slugs=args.slug, limit=args.limit, again=args.again,
            )
            for item in items:
                print(f"{item.slug}: {'ERROR, ' + item.error if item.error else item.kind}")
            print(f"\n{len(items)} artículo(s) en el plan. Revísalos en {directory / 'revision.html'}")
            return 1 if any(item.error for item in items) else 0
        if args.undo:
            report = await cover_refresh.undo(session, directory, slugs=args.slug)
        else:
            choose = dict(pair.split("=", 1) for pair in args.choose)
            report = await cover_refresh.apply(
                session, build_image_store(settings), directory, skip=args.skip, choose=choose
            )
    print("\n".join(map(str, report)) or "Nada que hacer")
    if conflicts := sum(outcome.conflict for outcome in report):
        print(f"\nINCOMPLETO: {conflicts} de {len(report)} no han quedado como se pedía (arriba, el motivo)")
        return 1
    return 0


# Los argumentos que no harían nada en cada modo.
_COVERS_UNUSED = {"dry_run": ("skip", "choose"), "undo": ("limit", "again", "skip", "choose"),
                  "apply": ("slug", "limit", "again")}


def _check_covers(args, parser: argparse.ArgumentParser) -> None:
    mode = "dry_run" if args.dry_run else "undo" if args.undo else "apply"
    name = {"dry_run": "con --dry-run", "undo": "con --undo", "apply": "al aplicar"}[mode]
    for option in _COVERS_UNUSED[mode]:
        if getattr(args, option) not in (None, [], False):
            parser.error(f"--{option} no sirve {name}")
    if args.again and args.slug:
        parser.error("--again no sirve con --slug: esos se generan siempre")
    if args.limit is not None and args.limit < 1:
        parser.error("--limit tiene que ser 1 o más")


def _print_outcomes(outcomes, done: str) -> int:
    """Una línea por elemento; código de salida 1 si alguno falló."""
    for outcome in outcomes:
        if not outcome.ok:
            print(f"{outcome.item}: ERROR, {outcome.detail}")
        else:
            print(f"{outcome.item}: {'NO se toca, ' + outcome.detail if outcome.detail else done}")
    return 0 if all(outcome.ok for outcome in outcomes) else 1


async def _status() -> None:
    from app.modules.blog_autopublish.infrastructure.repository import DriveImportRepository

    async with job_session(get_settings()) as session:
        for record in await DriveImportRepository(session).list_recent():
            print(f"{record.updated_at:%Y-%m-%d %H:%M} {record.status:12} {record.folder_name}")
            for item in record.missing or []:
                print(f"    FALTA: {item}")


def _drive_client(args) -> tuple[str, str]:
    """ID y secreto del cliente OAuth: del JSON que descarga Google Cloud o de
    `--client-id` (el secreto se pide sin eco para que no quede en el historial)."""
    if args.client_file:
        data = json.loads(Path(args.client_file).read_text(encoding="utf-8"))
        client = data.get("installed") or data.get("web") or {}
        if not client.get("client_id") or not client.get("client_secret"):
            sys.exit("El JSON no es un cliente OAuth de Google (falta client_id o client_secret).")
        return client["client_id"], client["client_secret"]
    if not args.client_id:
        sys.exit("Indica --client-file o --client-id.")
    return args.client_id, args.client_secret or getpass.getpass("Secreto del cliente OAuth: ")


def cmd_authorize_drive(args) -> None:
    """Flujo OAuth «App de escritorio» con redirección a 127.0.0.1."""
    env_path = Path(args.write_env) if args.write_env else None
    if env_path and not env_path.is_file():
        sys.exit(f"No existe el .env indicado: {env_path}")
    client_id, client_secret = _drive_client(args)
    port = args.port
    redirect = f"http://127.0.0.1:{port}/"
    state = secrets.token_urlsafe(16)
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": client_id,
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
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uri": redirect,
        "grant_type": "authorization_code",
    }, timeout=20)
    resp.raise_for_status()
    refresh = resp.json().get("refresh_token")
    if not refresh:
        sys.exit("Google no devolvió refresh token; revoca el acceso en tu cuenta y repite.")
    if env_path:
        write_env(env_path, {
            "GOOGLE_DRIVE_CLIENT_ID": client_id,
            "GOOGLE_DRIVE_CLIENT_SECRET": client_secret,
            "GOOGLE_DRIVE_REFRESH_TOKEN": refresh,
        })
        print(f"\nListo: credenciales de Google Drive guardadas en {env_path} (no se muestran).")
        return
    print("\nAñade al .env del NAS (y no lo compartas):\n")
    print(f"GOOGLE_DRIVE_CLIENT_ID={client_id}")
    print("GOOGLE_DRIVE_CLIENT_SECRET=<el secreto del cliente>")
    print(f"GOOGLE_DRIVE_REFRESH_TOKEN={refresh}")


def _choice(value: str) -> str:
    from app.modules.blog_autopublish.domain.cover_style import KINDS

    if value.partition("=")[2] not in KINDS:
        raise argparse.ArgumentTypeError(f"«{value}» no es <slug>=<{'|'.join(KINDS)}>")
    return value


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    auth = sub.add_parser("authorize-drive")
    auth.add_argument("--client-file", help="JSON del cliente OAuth descargado de Google Cloud")
    auth.add_argument("--client-id")
    auth.add_argument("--client-secret", help="Si se omite, se pide sin mostrarlo")
    auth.add_argument("--write-env", help="Guarda las tres credenciales en este .env sin mostrarlas")
    auth.add_argument("--port", type=int, default=8765)

    build = sub.add_parser("build")
    build.add_argument("--folder", required=True)
    build.add_argument("--out", required=True)

    imp = sub.add_parser("import")
    target = imp.add_mutually_exclusive_group(required=True)
    target.add_argument("--folder")
    target.add_argument("--drive-folder-id")
    imp.add_argument("--schedule", help="Fecha de publicación (hora de Madrid si no lleva zona)")

    again = sub.add_parser("requeue")
    again.add_argument("--drive-folder-id", nargs="+", required=True)
    again.add_argument("--backup-dir", required=True, help="Carpeta para la copia JSON de cada registro y su post")
    again.add_argument("--dry-run", action="store_true", help="Solo dice qué haría; no escribe nada")

    undo = sub.add_parser("restore")
    undo.add_argument("--backup", nargs="+", required=True, help="Copias JSON que escribió requeue")

    again = sub.add_parser("recut")
    again.add_argument("--dir", required=True, help="Carpeta del plan: fotos, copias de los artículos y plan.json")
    mode = again.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Prepara el plan sin escribir en la web")
    mode.add_argument("--undo", action="store_true", help="Devuelve las fotos anteriores")
    again.add_argument("--slug", nargs="+", default=[], help="Con --dry-run: solo estos artículos")
    again.add_argument("--include", nargs="+", default=[], help="Con --dry-run: ASIN que se rehacen en todo caso")
    again.add_argument("--skip", nargs="+", default=[], help="Al aplicar: ASIN que se dejan como están")

    covers = sub.add_parser("covers")
    covers.add_argument("--dir", required=True, help="Carpeta del plan: portadas anteriores, variantes y plan.json")
    mode = covers.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Genera las variantes sin escribir en la web")
    mode.add_argument("--undo", action="store_true", help="Devuelve las portadas anteriores")
    covers.add_argument("--slug", nargs="+", default=[], help="Con --dry-run o --undo: solo estos artículos")
    covers.add_argument("--limit", type=int, help="Con --dry-run: cuántos artículos se generan en esta ejecución")
    covers.add_argument("--again", action="store_true",
                        help="Con --dry-run: también los que ya tienen portada ilustrada")
    covers.add_argument("--skip", nargs="+", default=[], help="Al aplicar: artículos que se dejan como están")
    covers.add_argument("--choose", nargs="+", default=[], metavar="SLUG=VARIANTE", type=_choice,
                        help="Al aplicar: publica otra variante (frontal, angulo o uso; en un plan anterior, las suyas)")

    sub.add_parser("run-job")
    sub.add_parser("status")

    args = parser.parse_args()
    if args.command == "covers":
        _check_covers(args, covers)
    # Sin esto los avisos al canal Admin se darían por enviados sin salir.
    register_subscribers()
    if args.command == "authorize-drive":
        cmd_authorize_drive(args)
    elif args.command == "build":
        cmd_build(args)
    elif args.command == "import":
        asyncio.run(_import(args))
    elif args.command == "run-job":
        asyncio.run(_run_job())
    elif args.command == "requeue":
        sys.exit(asyncio.run(_requeue(args)))
    elif args.command == "recut":
        sys.exit(asyncio.run(_recut(args)))
    elif args.command == "covers":
        logging.basicConfig(level=logging.INFO, format="%(message)s")
        sys.exit(asyncio.run(_covers(args)))
    elif args.command == "restore":
        sys.exit(asyncio.run(_restore(args)))
    else:
        asyncio.run(_status())


if __name__ == "__main__":
    main()
