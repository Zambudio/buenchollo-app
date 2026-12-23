#!/bin/sh
# Copia de seguridad periódica de la base de datos de producción (AUD-03).
#
# La ejecuta el servicio `db-backup` de docker-compose.yml (imagen postgres:17).
# Usa el DATABASE_URL del .env del NAS, pasado al pooler de sesión (puerto
# 5432): pg_dump no funciona con el pooler de transacciones (6543).
#
# - Formato custom (-Fc), validado con `pg_restore -l` antes de darlo por bueno.
# - Cada BACKUP_INTERVAL_SECONDS (3 días por defecto). Al arrancar el contenedor
#   solo copia si la última ya tiene esa antigüedad: cada copia descarga la BD
#   entera y gasta la cuota de transferencia de Supabase.
# - Copia inmediata (antes de una migración): `sh /db_backup.sh now`.
# - Los datos de affiliate_feed_products no se copian: son ~3/4 del volcado y se
#   vuelven a descargar de Awin (ver docs/guides/BACKUP-RESTORE.md).
# - Tampoco los de search_misses: la política de privacidad promete borrar las
#   búsquedas a los 90 días y una copia las conservaría más tiempo.
# - Ni los de store_search_cache: la licencia de Amazon no deja guardarlos más de 24 h.
# - Retención: BACKUP_RETENTION_DAYS días (30 por defecto).
# - Nunca imprime la URL ni la contraseña.
set -u

BACKUP_DIR="${BACKUP_DIR:-/backups}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-30}"
INTERVAL_SECONDS="${BACKUP_INTERVAL_SECONDS:-259200}"
# Tras un fallo se reintenta antes, sin esperar el intervalo completo.
RETRY_SECONDS="${BACKUP_RETRY_SECONDS:-21600}"

session_url() {
  echo "$DATABASE_URL" | sed -e 's#^postgresql+asyncpg://#postgresql://#' -e 's#:6543/#:5432/#'
}

backup_once() {
  ts=$(date -u +%Y%m%dT%H%M%SZ)
  file="$BACKUP_DIR/bct-prod-$ts.dump"
  if ! pg_dump -Fc --no-owner --no-privileges \
    --exclude-table-data=public.affiliate_feed_products \
    --exclude-table-data=public.search_misses \
    --exclude-table-data=public.store_search_cache -f "$file.tmp" "$(session_url)"; then
    echo "[db-backup] ERROR: pg_dump falló ($ts)"
    rm -f "$file.tmp"
    return 1
  fi
  tables=$(pg_restore -l "$file.tmp" 2>/dev/null | grep -c "TABLE DATA")
  if [ "$tables" -eq 0 ]; then
    echo "[db-backup] ERROR: copia sin datos de tablas ($ts); se descarta"
    rm -f "$file.tmp"
    return 1
  fi
  mv "$file.tmp" "$file"
  sha=$(sha256sum "$file" | cut -c1-16)
  size=$(du -h "$file" | cut -f1)
  echo "[db-backup] OK $file ($size, $tables tablas con datos, sha256 $sha…)"
  find "$BACKUP_DIR" -name 'bct-prod-*.dump' -mtime +"$RETENTION_DAYS" -delete
}

if [ -z "${DATABASE_URL:-}" ]; then
  echo "[db-backup] ERROR: falta DATABASE_URL"
  exit 1
fi
mkdir -p "$BACKUP_DIR"

if [ "${1:-}" = "now" ]; then
  backup_once
  exit $?
fi

# Segundos que faltan para la siguiente copia según la última guardada (0 = ya toca).
seconds_until_next() {
  latest=$(ls -t "$BACKUP_DIR"/bct-prod-*.dump 2>/dev/null | head -n 1)
  [ -z "$latest" ] && { echo 0; return; }
  left=$((INTERVAL_SECONDS - $(date +%s) + $(stat -c %Y "$latest")))
  [ "$left" -gt 0 ] && echo "$left" || echo 0
}

while true; do
  wait_seconds=$(seconds_until_next)
  if [ "$wait_seconds" -gt 0 ]; then
    echo "[db-backup] Última copia reciente; la siguiente en $((wait_seconds / 3600)) h"
    sleep "$wait_seconds"
  elif ! backup_once; then
    sleep "$RETRY_SECONDS"
  fi
done
