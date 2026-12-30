# 🚀 08 · Despliegue

> **TL;DR** · La web es un Cloudflare Worker que se despliega solo al hacer merge a `main`.
> La API corre en Docker en el NAS Synology, expuesta con Cloudflare Tunnel, y ejecuta el
> **código del share montado**: desplegar es dejar el share en `main` y reiniciar los
> contenedores (o reconstruirlos si cambian las dependencias). Las migraciones Alembic se
> aplican solas al arrancar. La guía viva de Cloudflare es
> [`docs/guides/Cloudflare.md`](../guides/Cloudflare.md) y el acceso al NAS está en
> [`docs/guides/NAS-SSH.md`](../guides/NAS-SSH.md).

---

## 🏠 Arquitectura de producción

```text
Navegador ── HTTPS ──> Cloudflare Worker (frontend SSR)
    │
    └────── HTTPS ──> Cloudflare Tunnel ──> buenchollo-api (NAS)
                                              │
                                              ├─> buenchollo-scheduler
                                              ├─> PostgreSQL / Supabase Auth y Storage
                                              └─> Amazon · Keepa · IA · Telegram · Sentry
```

Contenedores del stack: `buenchollo-api`, `buenchollo-scheduler`, `cloudflared`, `buenchollo-rembg` (quitafondos
del publicador del blog), `buenchollo-whatsapp` y `buenchollo-db-backup`. Aparte, con su propio compose, va
`buenchollo-mensajero`, que publica el canal principal de Telegram ([`MENSAJERO-SERVICIO.md`](../guides/MENSAJERO-SERVICIO.md)). El NAS no
sirve el frontend ni abre puertos en el router.

---

## 🧱 Componentes del despliegue

### 🐳 Dockerfile y Compose

- Imagen base `python:3.11-slim`, dependencias de `requirements.txt` (sin las de desarrollo), usuario no root y `HEALTHCHECK` sobre `/health`.
- `docker-compose.yml` monta el código (`.:/app`) y arranca la API con
  `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000`: cada reinicio aplica las migraciones pendientes sin SSH adicional.
- `buenchollo-scheduler` usa el mismo código y `.env` con `python -m app.run_scheduler`. La API lleva `SCHEDULER_ENABLED=false` para que los jobs (revisión de precios, publicaciones programadas, resumen de alertas) no se dupliquen entre sus dos workers. Los trabajos se montan en `app/scheduler.py`.
- **Trabajos que empiezan tarde**: tienen 5 min de margen. El resumen del domingo da pasos cada 5 min de 22:32 a 23:57 y sale en el primero que pueda, así que un reinicio esa noche no lo pierde. Viven en memoria: lo que toque con el contenedor parado no se recupera (TD-72). Las programaciones y las colas de redes sí siguen, porque están en la base de datos.
- **Parar el scheduler** puede tardar hasta 2 min (`stop_grace_period: 120s`): espera a los trabajos en curso para no dejar un envío a medias. Se aplica al recrear el contenedor (`up -d`), no con `restart`.
- El contexto de build excluye `.env`, entornos virtuales y cachés.
- **Logs**: todos los servicios usan `logging: driver json-file` con rotación (3 × 10 MB, ancla `x-logging` del compose), no el driver «db» por defecto de Synology Container Manager. El 2026-12-10 ese driver dejó de leer la salida, el scheduler se quedó colgado escribiendo un log y no salió ninguna publicación programada durante horas. Se leen con `docker logs <contenedor>`; el visor de Container Manager ya no los muestra. Además, la aplicación escribe los logs desde una cola acotada en un hilo aparte (`app/core/logging.py`), también los de `uvicorn` y `uvicorn.access`: si la salida se bloquea se pierden líneas, pero no se para nada. Las INFO/DEBUG se descartan primero (el 10 % de la cola queda reservado a WARNING o más grave) y, cuando vuelve a haber hueco, sale un `warning` «N líneas de log descartadas» (como mucho uno por minuto). `apscheduler` va en `WARNING`. El scheduler inicializa Sentry como la API (si `SENTRY_DSN` está puesto), así que sus errores llegan aunque la salida de logs esté bloqueada.
- **Aviso de programaciones atrasadas**: la API (no el scheduler, que es lo que se vigila) revisa cada 5 min las programaciones en «programado» con más de 15 min de retraso y avisa una vez por programación a un chat **privado** de Telegram (`TELEGRAM_OPS_CHAT_ID`), nunca al grupo de administración. Con la variable vacía, o si no es un id positivo o coincide con `TELEGRAM_MAIN_CHANNEL_ID`/`TELEGRAM_ADMIN_CHANNEL_ID`, no se envía nada: el aviso queda como `warning` en el log de la API, que además avisa del motivo al arrancar. Si llega ese aviso, revisa `buenchollo-scheduler` ([`09-troubleshooting.md`](09-troubleshooting.md#-el-scheduler-no-publica-las-programaciones)).

### 🛠️ Migraciones (Alembic)

Cadena incremental desde el baseline `20260527120000_baseline.py`. Guía: [`MIGRATIONS.md`](../guides/MIGRATIONS.md).

### 📝 Variables clave del `.env` del NAS

El `.env` del NAS es independiente del local y nunca se versiona (lista completa en [`04-configuration.md`](04-configuration.md)).

| Variable | Valor en producción |
|---|---|
| `APP_ENV` | `production` (con `local` la API acepta CORS desde `localhost` y no envía HSTS) |
| `LOG_LEVEL` | `INFO` |
| `CORS_ORIGINS` | `https://buenchollotech.com,https://www.buenchollotech.com` |
| `SENTRY_DSN` / `SENTRY_ENVIRONMENT` | DSN del proyecto (vacío = Sentry desactivado) / `production` |
| `AMAZON_AFFILIATE_TAG` | Con valor. Solo un valor explícitamente vacío aborta el arranque en producción |
| `TELEGRAM_ENABLED` | `true` (en local y en las pruebas es `false`) |
| `TELEGRAM_OPS_CHAT_ID` | Chat privado del dueño con el bot, para avisos de operación (ver abajo). Vacío → solo log |
| `ADMIN_NOTIFICATION_EMAIL` | Buzón que recibe el aviso de cada propuesta de chollo (requiere SMTP) |

**Obtener `TELEGRAM_OPS_CHAT_ID`** (chat personal del dueño con el bot):

1. En Telegram, abre el bot de BuenCholloTech, pulsa **Iniciar** y mándale cualquier mensaje (sin ese primer mensaje el bot no puede escribirte).
2. Desde el PC: `curl -s "https://api.telegram.org/bot<TELEGRAM_BOT_TOKEN>/getUpdates"` y copia `result[].message.chat.id` de tu mensaje (número positivo; `chat.type` = `private`). No pegues el token en el chat ni en logs.
3. Ponlo en el `.env` del NAS (`TELEGRAM_OPS_CHAT_ID=123456789`) y recrea la API (`docker-compose -p buenchollo-api up -d --force-recreate buenchollo-api`).
4. Comprobación: `curl -s -X POST "https://api.telegram.org/bot<TOKEN>/sendMessage" -d chat_id=<ID> -d text=prueba` → te llega «prueba» por privado.

Un `docker restart` **no** recarga el `env_file`: tras cambiar el `.env`, recrear con `docker-compose up -d --force-recreate <servicio>`.

---

## 🌐 Frontend: Cloudflare Workers

El frontend es TanStack Start con SSR, desplegado como Worker (`buenchollo-web/wrangler.jsonc`, `main: @tanstack/react-start/server-entry`). El Worker renderiza en el edge y sirve los estáticos de `dist/client`.

```bash
cd buenchollo-web
npm run build      # dist/client (estáticos) + dist/server (Worker SSR)
```

| Opción | Cómo | Previews por rama |
|---|---|---|
| Workers Builds (Git) — **la que se usa** | Repositorio conectado, root `buenchollo-web`, build `npm run build`, deploy `wrangler deploy` | Sí, automáticos |
| Wrangler CLI | `cd buenchollo-web && npx wrangler deploy` | Manual (`--name` distinto) |

Push a `main`: despliegue a producción. Push a otra rama: versión *preview* con su URL `*.workers.dev`.

**Variables de build** (`VITE_*`): se incrustan en el bundle al construir, por eso se definen como *build variables* en el panel de Workers Builds y no existe `.env.production` en el repo.

```
VITE_API_URL=https://api.buenchollotech.com
VITE_SUPABASE_URL=https://<ref>.supabase.co
VITE_SUPABASE_PUBLISHABLE_KEY=<anon key, pública por diseño>
```

**Dominio y DNS**: `buenchollotech.com` y `www` son *Custom Domains* del Worker (Cloudflare crea los registros). `api` apunta al Tunnel. TLS, redirecciones y WAF: [`Cloudflare.md`](../guides/Cloudflare.md).

**Supabase Auth → URL Configuration**: Site URL `https://buenchollotech.com` y Redirect URLs `https://buenchollotech.com/**` y `https://www.buenchollotech.com/**`, sin `localhost`. Sin ellas, Google OAuth vuelve al Site URL en lugar de a la página de origen.

---

## 🚀 Desplegar la API en el NAS

El NAS ve el share de red en tiempo real y los contenedores montan esa carpeta, por lo que la **rama activa del share es la que ejecuta producción** en cuanto se reinicia un contenedor. Por eso el share debe estar siempre en `main` y nunca se cambia de rama allí para probar (usa un clon local; ver [`LOCAL-ENV.md`](../guides/LOCAL-ENV.md)). El NAS no tiene `git`: el `git pull` se hace desde la máquina de trabajo sobre el share.

1. **Merge a `main`** con el CI en verde. La web se redespliega sola; hasta que la API se actualice, las pantallas nuevas pueden llamar a endpoints que todavía no existen (ventana de minutos). Si hay migraciones o endpoints nuevos, actualiza la API justo después del merge.
2. **Backup previo** de la base de producción, siempre antes de aplicar migraciones:
   `pg_dump -Fc` con cliente PostgreSQL 17 y comprobación con `pg_restore -l`. Guarda el volcado en `<RUTA_BACKUPS>` y verifica que existe. El `.env` guarda `DATABASE_URL` entre comillas y `--env-file` las conserva: quítalas antes de validar el esquema de la URL. Ejecuta los scripts remotos desde Bash con heredoc; canalizarlos desde PowerShell añade BOM y CRLF.
3. **Actualizar el share a `main`**: para el entorno local si está arrancado sobre el share y haz `git pull --ff-only` en `main`.
4. **Aplicar el cambio** por SSH ([`NAS-SSH.md`](../guides/NAS-SSH.md) §1.1):
   - Antes de reiniciar el scheduler, mira en `/admin/automatico` y en el calendario que no haya una publicación a punto de salir: la publicación automática saca una cada 15-60 min.
   - Sin dependencias nuevas: `docker restart buenchollo-api buenchollo-scheduler`. Si ha cambiado el `.env`, no basta: hay que recrearlos con `--force-recreate`.
   - Con cambios en `requirements.txt` o `Dockerfile`: `docker-compose build && docker-compose up -d`. Un reinicio simple no basta: la imagen antigua no tendría las dependencias nuevas y la API no arrancaría.
   - Con cambios en `whatsapp-gateway/`: `docker-compose -p buenchollo-api build buenchollo-whatsapp` y `docker-compose -p buenchollo-api up -d buenchollo-whatsapp`; la sesión vinculada se conserva ([`WHATSAPP.md`](../guides/WHATSAPP.md#cortes-cada-50-minutos)).
   - `buenchollo-rembg`: tras recrearlo, descarga los dos modelos antes de la siguiente pasada del publicador con
     `docker exec buenchollo-rembg rembg d isnet-general-use u2net` ([`BLOG-AUTOPUBLICADOR.md`](../guides/BLOG-AUTOPUBLICADOR.md#despliegue)).
   - Con cambios en `docker-compose.yml` (p. ej. el driver de logs): `docker-compose -p buenchollo-api up -d` recrea solo los servicios cuya configuración cambió. Un `docker restart` no aplica cambios del compose. Para comprobar el driver: `docker inspect -f '{{.HostConfig.LogConfig.Type}}' buenchollo-scheduler` → `json-file`.
5. **Verificar**:
   - `https://api.buenchollotech.com/health` (200, `"environment":"production"`) y `/health/ready`.
   - `docker exec buenchollo-api alembic current` apunta a la cabeza esperada.
   - Un endpoint nuevo del cambio y los logs de arranque sin errores.
6. **Anotar** el despliegue en [`PROJECT_STATUS.md`](../../PROJECT_STATUS.md) (merge, revisión Alembic, resultado).

> ⚠️ Nunca reinicies los contenedores con el share en una rama distinta de `main` o con código desfasado respecto a la base: el arranque ejecuta Alembic y la API caería con `Can't locate revision` o con `ModuleNotFoundError` si faltan dependencias.

> 🔒 Recomendado, aún sin aplicar: `docker-compose.yml` publica `8001:8000` en el host. El rate limiting confía en `CF-Connecting-IP`, así que un cliente de la LAN que salte Cloudflare podría falsificarla. Enlazar a loopback (`127.0.0.1:8001:8000`) no afecta a `cloudflared`, que llega por la red de Compose.

---

## ✅ Comprobaciones post-despliegue

- [ ] `https://buenchollotech.com` carga y `https://api.buenchollotech.com/health` responde `200`.
- [ ] Login con Google funciona y una petición autenticada (favoritos, voto) responde bien.
- [ ] Un usuario sin rol admin recibe `403` en `/v1/deals/admin/*`.
- [ ] Los logs del contenedor no muestran errores de CORS.
- [ ] HTTP redirige a HTTPS y las cabeceras de seguridad están presentes:

```bash
curl -sI https://api.buenchollotech.com/health | \
  grep -iE "content-security|x-frame|x-content-type|referrer|permissions|strict-transport"
```

El guion manual completo antes de un release es [`SMOKE-TEST.md`](../guides/SMOKE-TEST.md).

---

## 🔙 Rollback

- **Web**: revertir el merge en `main` (se redespliega sola) o elegir la versión anterior del Worker en Cloudflare.
- **API sin migraciones nuevas**: volver el share al commit anterior de `main` (`git checkout <commit>` desde la máquina de trabajo, no en el NAS) y `docker restart buenchollo-api buenchollo-scheduler`; si cambiaron dependencias, `docker-compose build && docker-compose up -d`. **Si se vuelve a antes de la PR #187, recrea también
  `buenchollo-rembg` con el compose anterior**, a la vez que el scheduler o antes: un `restart` no basta. El scheduler antiguo no se
  entiende con el servidor nuevo del quitafondos y dejaría hasta 3 borradores por hora. Después, corregir en `develop` y volver a `main` con el arreglo.
- **Pasarela de WhatsApp**: su código va dentro de la imagen, así que ni el `git checkout` ni un `restart` lo cambian. Con el share en el commit anterior,
  repite `docker-compose -p buenchollo-api build buenchollo-whatsapp` y `docker-compose -p buenchollo-api up -d buenchollo-whatsapp`; la sesión se conserva. Vuelven los cortes cada 50 minutos.
- **Volver a antes de la revisión general (PR #236)**: la versión anterior escribe otra vez en el registro las claves de la TD-114, aunque ya se hayan
  regenerado. Al volver a la versión nueva, regenerarlas de nuevo y recrear `buenchollo-api` y `buenchollo-scheduler` para borrar esos registros. Mientras tanto, no compartir los registros.
- **API con migraciones nuevas**: el arranque ejecuta `alembic upgrade head`, así que el código desplegado debe seguir conteniendo los ficheros de las revisiones aplicadas. Antes de volver al commit anterior, ejecuta `alembic downgrade <revisión anterior>` con el código nuevo todavía en el share, y solo si esa migración es la última (si la API no arranca, antes `docker stop buenchollo-api`, porque al reiniciarse sola volvería a aplicarla; pasos en [«Volver atrás»](../guides/PUBLICACION-AUTOMATICA.md#volver-atrás)): un `downgrade` deshace también **todas las posteriores**, aunque sean de otra funcionalidad. Revisa el `downgrade()` de cada migración: varias eliminan tablas con datos (propuestas, publicaciones de Telegram, votos de producto, catálogo) y esos datos se pierden; el `pg_dump` previo es la red de seguridad. Lo preferible es no hacer downgrade: revertir solo el código de la funcionalidad y conservar los ficheros de migración.

---

<p align="center">
  <a href="07-security.md">← Anterior: Seguridad</a> ·
  <a href="00-index.md">Índice</a> ·
  <a href="09-troubleshooting.md">Siguiente: Troubleshooting →</a>
</p>
