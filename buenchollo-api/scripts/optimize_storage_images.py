"""Convierte a WebP las imágenes pesadas ya subidas a Storage (blog y avatares).

Uso (desde buenchollo-api/):

    python scripts/optimize_storage_images.py --backup-dir <carpeta>           # ensayo
    python scripts/optimize_storage_images.py --backup-dir <carpeta> --apply   # escribe

Reescribe cada objeto EN SU MISMA RUTA (con `image/webp` como tipo): no cambia
ninguna URL de los artículos ni las que ya conocen buscadores y redes. El
original se guarda antes en `--backup-dir`; para volver atrás, se sube de nuevo.

No toca `deal-images`: Telegram e Instagram usan esas fotos y necesitan JPEG.
Necesita DATABASE_URL, SUPABASE_URL y SUPABASE_KEY. No imprime claves.
"""

import argparse
import asyncio
import sys
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from supabase import create_client  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.jobs import job_session  # noqa: E402

# Lado máximo por bucket.
BUCKETS = {"blog-images": 1600, "avatars": 512}
MIN_BYTES = 30 * 1024
# Por debajo de este ahorro no compensa volver a comprimir con pérdida.
MIN_SAVING = 0.25
QUALITY = 85

_QUERY = text("""
    SELECT bucket_id, name, (metadata->>'size')::bigint AS size, metadata->>'mimetype' AS mime
    FROM storage.objects
    WHERE bucket_id = ANY(:buckets)
      AND metadata->>'mimetype' IN ('image/png', 'image/jpeg')
      AND (metadata->>'size')::bigint >= :min_bytes
    ORDER BY (metadata->>'size')::bigint DESC
""")


def to_webp(data: bytes, max_side: int) -> bytes:
    with Image.open(BytesIO(data)) as opened:
        image = ImageOps.exif_transpose(opened)
        has_alpha = image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info
        image = image.convert("RGBA" if has_alpha else "RGB")
        image.thumbnail((max_side, max_side), Image.LANCZOS)
        out = BytesIO()
        image.save(out, format="WEBP", quality=QUALITY, method=6)
        return out.getvalue()


async def _candidates(settings) -> list:
    async with job_session(settings) as session:
        result = await session.execute(_QUERY, {"buckets": list(BUCKETS), "min_bytes": MIN_BYTES})
        return list(result.mappings())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--backup-dir", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    settings = get_settings()
    storage = create_client(settings.supabase_url, settings.supabase_key).storage
    before = after = changed = failed = 0
    for row in asyncio.run(_candidates(settings)):
        bucket, name = row["bucket_id"], row["name"]
        backup = args.backup_dir / bucket / name
        try:
            # El ensayo ya deja el original en disco: al aplicar no se vuelve a descargar.
            original = backup.read_bytes() if backup.exists() else storage.from_(bucket).download(name)
            if len(original) != row["size"]:
                raise ValueError(f"tamaño inesperado: {len(original)} en vez de {row['size']}")
            backup.parent.mkdir(parents=True, exist_ok=True)
            backup.write_bytes(original)
            webp = to_webp(original, BUCKETS[bucket])
            if len(webp) > len(original) * (1 - MIN_SAVING):
                continue
            if args.apply:
                storage.from_(bucket).update(
                    name, webp, {"content-type": "image/webp", "cache-control": "31536000", "upsert": "true"}
                )
        except Exception as exc:
            failed += 1
            print(f"ERROR {bucket}/{name}: {type(exc).__name__}: {exc}")
            continue
        changed += 1
        before += len(original)
        after += len(webp)
        print(f"{len(original) // 1024:>5} KB -> {len(webp) // 1024:>4} KB  {bucket}/{name}")
    mode = "Convertidas" if args.apply else "ENSAYO, se convertirían"
    print(f"{mode}: {changed} ({before / 1e6:.1f} MB -> {after / 1e6:.1f} MB); fallos: {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
