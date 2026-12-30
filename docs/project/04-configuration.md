# ⚙️ 04 · Configuración

> **TL;DR** · Variables de entorno separadas por contexto: backend
> (`.env`), frontend (`.env.local`), CI (dummies en `ci.yml`). Lo
> sensible nunca toca el repo. Defaults seguros: `LOG_LEVEL=INFO`,
> `CORS_ORIGINS` con lista explícita.

---

## 🐍 Backend (`buenchollo-api/.env`)

### ✅ Obligatorias para arrancar

| Variable | Descripción | Ejemplo |
|---|---|---|
| 🔒 `DATABASE_URL` | Conexión asyncpg al pooler PgBouncer (puerto **6543**) | `postgresql+asyncpg://postgres.<ref>:<pwd>@aws-0-…pooler.supabase.com:6543/postgres` |
| 🔑 `SUPABASE_URL` | URL del proyecto (sin `/rest/v1/`) | `https://<ref>.supabase.co` |
| 🔐 `SUPABASE_KEY` | **service_role key** (privada, bypassa RLS). **NO** la anon key | `eyJ...` |
| 🌐 `CORS_ORIGINS` | Lista separada por comas. ⚠️ Con `APP_ENV=production` la API no arranca si lleva `*`, que es el valor por defecto si falta | `http://localhost:8080,http://localhost:8081` |

`SUPABASE_JWT_SECRET` solo es necesario para proyectos antiguos que todavía
firmen JWT con HS256. La configuración actual valida ES256 mediante JWKS y puede
dejarlo vacío.

### 🎛️ Opcionales (defaults seguros)

| Variable | Default | Descripción |
|---|---|---|
| `APP_NAME` | `BuenChollo API` | Nombre que se loguea al arrancar |
| `APP_ENV` | `local` | `local` · `staging` · `production`. En `production` se activa HSTS, se desactiva `/docs` y la API no arranca si `CORS_ORIGINS` lleva `*` |
| `LOG_LEVEL` | `INFO` | `DEBUG` · `INFO` · `WARNING` · `ERROR`. ⚠️ Nunca DEBUG en prod |
| `LOG_FORMAT` | `json` | `json` (Loki/ELK) o `text` (legible local) |
| `RATE_LIMIT_ENABLED` | `true` | Desactiva todos los `@limiter.limit` sin tocar código |
| `SCHEDULER_ENABLED` | `true` | Ejecuta mantenimiento y publicación programada en la API; en Docker la API usa `false` porque `buenchollo-scheduler` lo ejecuta una sola vez |

### 👁️ Analítica first-party

| Variable | Default | Descripción |
|---|---|---|
| `ANALYTICS_HASH_SECRET` | fallback a `SUPABASE_KEY` | Secreto HMAC dedicado para seudonimizar los identificadores de visitante y sesión. La IP no se almacena. En producción debe ser una cadena larga y aleatoria distinta de otras claves |
| `ANALYTICS_RETENTION_MONTHS` | `25` | Retención de eventos; admite de 1 a 25 meses |

La ausencia de `ANALYTICS_HASH_SECRET` no impide arrancar por compatibilidad,
pero el `.env` de producción ya debe incluirlo. Cambiarlo reinicia la continuidad
de los identificadores seudónimos, no descifra datos anteriores.

### 🐛 Sentry (opcional)

| Variable | Default | Descripción |
|---|---|---|
| `SENTRY_DSN` | (vacío) | Vacío para desactivar tracking |
| `SENTRY_ENVIRONMENT` | hereda APP_ENV | Etiqueta del entorno |
| `SENTRY_TRACES_SAMPLE_RATE` | `0.0` | 0.0 sólo errores, >0 captura performance |
| `SENTRY_RELEASE` | (vacío) | Versión para correlacionar con despliegues |

### 🛒 Amazon Creators API (⚠️ obligatorias para el autocomplete)

| Variable | Descripción |
|---|---|
| `AMAZON_CLIENT_ID` | Credencial LWA |
| `AMAZON_CLIENT_SECRET` | Credencial LWA |
| `AMAZON_AFFILIATE_TAG` | p.ej. `buenchollo0b-21`. **No puede estar vacío con `APP_ENV=production`**: la API se niega a arrancar (validador de `Settings`). Es el tag que se fuerza en todo enlace `amazon.es` publicado |
| `AMAZON_API_VERSION` | `3.2` (no cambiar salvo indicación de Amazon) |
| `AMAZON_CREDENTIAL_VERSION` | Override opcional de la versión enviada en la credencial; vacío hereda `AMAZON_API_VERSION` |

### 🤖 Motor de IA Unificado (OmniRoute / OpenCode / Modelos Gratuitos / Fallback)

| Variable | Obligatoria | Descripción |
|---|---|---|
| `AI_PROVIDER` | — | `omniroute` (por defecto), `opencode`, `groq`, `openrouter`, `ollama`, `openai` |
| `AI_BASE_URL` | ⚠️ | Endpoint OpenAI-compatible (`http://127.0.0.1:20128/v1` en local/NAS, o URL cloud) |
| `AI_MODEL` | ⚠️ | Modelo principal gratuito (ej: `omniroute/oc/deepseek-v4-flash-free`) |
| `AI_FALLBACK_MODELS` | — | Cascada de modelos separados por comas si el principal falla (429/timeout) |
| `AI_API_KEY` | — | Clave de API o token (opcional si OmniRoute local no requiere auth) |
| `AI_TEMPERATURE` | — | Temperatura por defecto (`0.2`) |
| `AI_TIMEOUT_SECONDS` | — | Timeout de las llamadas a OpenAI en segundos (`25.0`). Los modelos gratuitos usan como mucho 3,5 s, para pasar rápido al siguiente |
| `AI_MAX_EMPTY_RESPONSES` | — | Cuántos modelos gratuitos se prueban antes de pasar a OpenAI (`3`) |

#### 🤖 OpenAI (último recurso y motor del panel)

| Variable | Descripción |
|---|---|
| `OPENAI_API_KEY` | Clave de OpenAI (`sk-...`). Último intento de la cascada; también la usan el publicador del blog y la publicación automática |
| `OPENAI_MODEL` | `gpt-6-luna` por defecto. Respaldo de los modelos gratuitos y motor «OpenAI» del panel (fichas y textos de Telegram) |

> 🔁 **Orden de los intentos** (`llm_client.py`): primero los modelos gratuitos
> de `AI_MODEL` y `AI_FALLBACK_MODELS` en `AI_BASE_URL`; si fallan y hay
> `OPENAI_API_KEY`, un último intento en la API oficial de OpenAI con
> `OPENAI_MODEL`. En el panel se puede forzar «OmniRoute» (sin OpenAI) u
> «OpenAI» (solo OpenAI).

> 🐢 `/products/preview-from-url` hace 2 llamadas a OmniRoute en paralelo
> (`ProductAIEnricher`) y puede rondar 10-20s con modelos gratuitos/locales;
> por eso `previewFromUrl` en el frontend usa un timeout propio de 45s en vez
> del de 15s por defecto de `apiClient` (`services/api/products.ts`).

### ✈️ Telegram (⚠️ obligatorias para publicar al canal)

| Variable | Descripción |
|---|---|
| `TELEGRAM_BOT_TOKEN` | Token del bot (BotFather) |
| `TELEGRAM_MAIN_CHANNEL_ID` | ID del canal público (`-100…`) |
| `TELEGRAM_ADMIN_CHANNEL_ID` | ID de chat privado del admin o canal de pruebas; recibe cancelaciones automáticas |
| `TELEGRAM_OPS_CHAT_ID` | Chat **privado** (p. ej. el chat personal del dueño con el bot) para avisos de operación: programaciones con más de 15 min de retraso. Nunca el canal público. Debe ser un id positivo distinto de los canales; vacío o inválido → no se envía nada y el aviso queda solo en el log. Cómo obtenerlo: [`08-deployment.md`](08-deployment.md#-variables-clave-del-env-del-nas) |
| `TELEGRAM_ENABLED` | `true` (por defecto); `false` deja de publicar en Telegram |
| `TELEGRAM_RELAY_ENABLED` | `false` por defecto; `true`: el canal principal lo publica el mensajero y el bot queda de reserva ([ADR-031](../adr/ADR-031-mensajero-telegram.md), guía [`MENSAJERO-SERVICIO.md`](../guides/MENSAJERO-SERVICIO.md)) |
| `TELEGRAM_RELAY_URL` | URL interna del mensajero (`http://buenchollo-mensajero:8080`) |
| `TELEGRAM_RELAY_TOKEN` | Secreto compartido entre la API y el mensajero |
| `WEEKLY_DIGEST_ENABLED` | `true` (por defecto): resumen semanal de los domingos, en el canal principal de Telegram |
| `PUBLIC_SITE_URL` | URL pública de la web para los enlaces (`https://buenchollotech.com`) |
| `DEAL_CARD_ENABLED` | `true` (por defecto): la imagen de cada chollo es la tarjeta de oferta ([ADR-021](../adr/ADR-021-tarjeta-oferta-telegram.md)); `false`: la foto del producto tal cual |

**Instagram** ([ADR-022](../adr/ADR-022-publicacion-instagram.md), guía [`INSTAGRAM.md`](../guides/INSTAGRAM.md)):

| Variable | Descripción |
|---|---|
| `INSTAGRAM_ENABLED` | `false` por defecto. `true`: los chollos del canal principal se publican también en el feed |
| `INSTAGRAM_ACCESS_TOKEN` | Token de larga duración de la API con inicio de sesión de Instagram; solo siembra la BD (el scheduler lo renueva) |
| `INSTAGRAM_USER_ID` | Id de la cuenta profesional de Instagram; obligatorio con token de usuario del sistema (`EAA…`) |
| `INSTAGRAM_CHANNELS` | Canales de Telegram cuyos chollos van también a Instagram: `main`, `admin` o ambos (prod: `main,admin`) |
| `INSTAGRAM_GRAPH_VERSION` | Versión de la Graph API (`v23.0`) |
| `INSTAGRAM_HASHTAGS` | Hashtags fijos sin `#`, separados por espacios |
| `PUBLIC_API_URL` | URL pública de la API (`https://api.buenchollotech.com`): de aquí descarga Instagram la imagen |

**Canal de WhatsApp** ([ADR-024](../adr/ADR-024-publicacion-canal-whatsapp.md), guía [`WHATSAPP.md`](../guides/WHATSAPP.md)):

| Variable | Descripción |
|---|---|
| `WHATSAPP_ENABLED` | `false` por defecto (en producción `true` desde el 2026-11-26) |
| `WHATSAPP_GATEWAY_URL` | URL interna de la pasarela (`http://buenchollo-whatsapp:3000`) |
| `WHATSAPP_GATEWAY_TOKEN` | Secreto compartido API ↔ pasarela (≥ 24 caracteres) |
| `WHATSAPP_CHANNEL` | Enlace de invitación del Canal o su JID (`…@newsletter`) |
| `WHATSAPP_CHANNELS` | Canales de Telegram cuyos chollos van también al Canal: `main`, `admin` o ambos |
| `WHATSAPP_MIN_INTERVAL_MINUTES` | Minutos mínimos entre dos publicaciones (`20`) |
| `WHATSAPP_DAILY_LIMIT` | Máximo de publicaciones al día, hora de Madrid (`15` por defecto; `48` en producción desde el 2026-12-05) |
| `WHATSAPP_PAIRING_PHONE` | Opcional: vincular con número de teléfono en vez de QR |

**Facebook** ([ADR-025](../adr/ADR-025-publicacion-pagina-facebook.md), guía [`FACEBOOK.md`](../guides/FACEBOOK.md)):

| Variable | Descripción |
|---|---|
| `FACEBOOK_ENABLED` | `false` por defecto. `true`: los chollos de `FACEBOOK_CHANNELS` se publican también en la página |
| `FACEBOOK_ACCESS_TOKEN` | Token del usuario del sistema `bct-publicador` (`EAA…`, sin caducidad) con permisos de página; de él sale el de la página |
| `FACEBOOK_PAGE_ID` | Id de la página para la API (`1407115035828198`; no el de la URL del perfil) |
| `FACEBOOK_CHANNELS` | Canales de Telegram que cuentan: `main`, `admin` o ambos (prod: `main,admin`) |
| `FACEBOOK_GRAPH_VERSION` | Versión de la Graph API (`v23.0`) |
| `FACEBOOK_HASHTAGS` | Hashtags fijos sin `#`, separados por espacios |
| `FACEBOOK_DISCLOSURE` | Aviso de afiliado al pie de cada post (vacío = sin aviso) |

El worker se ejecuta en marcas exactas de cinco minutos. Precomprueba las ofertas
del siguiente intervalo y vuelve a verificarlas en la hora programada antes de
publicar. Requiere también `DATABASE_URL`, las credenciales de Amazon y los tres
valores de Telegram; sin ellos la programación queda en `error` y no se activa.

### 🔗 Awin y Tradedoubler (opcional)

Guía: [`AFFILIATE-NETWORKS.md`](../guides/AFFILIATE-NETWORKS.md).

| Variable | Default | Descripción |
|---|---|---|
| `AWIN_PUBLISHER_ID` | (vacío) | Id de editor en Awin |
| `AWIN_ACCESS_TOKEN` | (vacío) | Token de la API de Awin (programas y su estado) |
| `AWIN_FEED_API_KEY` | (vacío) | Clave de los catálogos de productos |
| `AWIN_RATE_LIMIT_PER_MINUTE` | `20` | Llamadas a Awin por minuto |
| `AWIN_FEED_MAX_DOWNLOAD_MB` / `AWIN_FEED_MAX_UNCOMPRESSED_MB` / `AWIN_FEED_MAX_ROWS` | `200` / `1500` / `300000` | Topes al descargar un catálogo |
| `TRADEDOUBLER_SITE_ID` | (vacío) | Id del sitio en Tradedoubler |
| `TRADEDOUBLER_PRODUCTS_TOKEN` | (vacío) | Token de la API de productos |

### ✉️ Correo (SMTP)

| Variable | Default | Descripción |
|---|---|---|
| `SMTP_HOST` / `SMTP_PORT` | `smtp.zoho.eu` / `465` | Servidor de salida |
| `SMTP_USER` / `SMTP_PASSWORD` | (vacío) | Credenciales; sin ellas no se envía correo |
| `SMTP_FROM_EMAIL` / `SMTP_FROM_NAME` / `SMTP_REPLY_TO` | ver `config.py` | Remitente y dirección de respuesta |
| `SMTP_USE_SSL` | `true` | SSL directo |
| `SMTP_TIMEOUT_SECONDS` | `10` | Espera máxima |

### 🌐 Cloudflare Tunnel

`TUNNEL_TOKEN` no lo lee la API: lo usa el contenedor `cloudflared` de
`docker-compose.yml`, que lo toma del mismo `.env`. Solo hace falta en el NAS; en
`.env.example` está comentada.

### 📬 Propuestas de usuarios (opcional)

| Variable | Descripción |
|---|---|
| `ADMIN_NOTIFICATION_EMAIL` | Correo que recibe un aviso por cada nueva propuesta de chollo (vacío = sin aviso). Requiere SMTP configurado. En producción: el buzón del propietario |

> Dependencias nuevas de la API que exigen **rebuild** de la imagen: `Pillow` (imágenes) y `limits` (fijado porque `rate_limit.py` lo importa directamente).

### 📝 Blog (opcional)

| Variable | Default | Descripción |
|---|---|---|
| `BLOG_AFFILIATE_DOMAINS` | (vacío) | Dominios afiliados adicionales, separados por comas, que el editor puede tratar como enlaces comerciales |

**Publicador automático desde Drive** ([ADR-027](../adr/ADR-027-publicador-automatico-blog.md), guía [`BLOG-AUTOPUBLICADOR.md`](../guides/BLOG-AUTOPUBLICADOR.md)):

| Variable | Default | Descripción |
|---|---|---|
| `BLOG_AUTOPUBLISH_ENABLED` | `false` | `true`: el job horario programa los artículos de «Sin publicar» |
| `BLOG_AUTOPUBLISH_AUTHOR_ID` | (vacío) | UUID del perfil que firma los artículos |
| `BLOG_AUTOPUBLISH_AI_MODEL` | `gpt-6-luna` | Decisiones (portada, producto, categoría); usa `OPENAI_API_KEY` |
| `BLOG_AUTOPUBLISH_WRITER_MODEL` | `gpt-6-luna` | Redacción de sustitutos y ajuste de menciones |
| `BLOG_AUTOPUBLISH_COVER_MODEL` | `gpt-image-2.5-flare` | Portada generada cuando la carpeta no trae ninguna foto (las SVG nunca se usan) |
| `BLOG_AUTOPUBLISH_COVER_QUALITY` | `medium` | Calidad de esa portada (~0,02-0,03 USD) |
| `REMBG_URL` | `http://buenchollo-rembg:7000` | Servicio que quita el fondo a las fotos |
| `GOOGLE_DRIVE_CLIENT_ID` / `GOOGLE_DRIVE_CLIENT_SECRET` / `GOOGLE_DRIVE_REFRESH_TOKEN` | (vacío) | OAuth de Drive («App de escritorio»); el token sale de `scripts/blog_autopublish.py authorize-drive` |
| `BLOG_DRIVE_PENDING_FOLDER_ID` / `BLOG_DRIVE_PUBLISHED_FOLDER_ID` | carpetas reales | «Sin publicar» y «Publicados» |

**Buscar en otras tiendas** ([ADR-032](../adr/ADR-032-buscar-en-otras-tiendas.md)). Todas son opcionales; se aplican al reiniciar la API:

| Variable | Default | Descripción |
|---|---|---|
| `STORE_SEARCH_ENABLED` | `true` | `false` oculta el botón y cierra la búsqueda |
| `STORE_SEARCH_AMAZON_DAILY_LIMIT` | `150` | Búsquedas en Amazon al día, aparte de las de las publicaciones; `0` = solo las demás tiendas |
| `STORE_SEARCH_AWIN_ADVERTISERS` | `124624` | Tiendas de Awin que se consultan (advertiser id, separados por comas); solo si su programa admite comparadores |
| `STORE_SEARCH_UNCONFIRMED_ADVERTISERS` | `25399` | De ellas, las que llevan en cada artículo «Disponibilidad y envío por confirmar en la tienda» (Carrefour); vacío = ninguna |
| `AMAZON_PACE_ENABLED` | `true` | Turno común de llamadas a Amazon entre la API, el scheduler y el blog; reiniciar también el scheduler |

**Publicación automática de chollos** ([ADR-029](../adr/ADR-029-publicacion-automatica-chollos.md), guía [`PUBLICACION-AUTOMATICA.md`](../guides/PUBLICACION-AUTOMATICA.md)). Todas son opcionales; se enciende desde el panel, no aquí:

| Variable | Default | Descripción |
|---|---|---|
| `AUTOPILOT_MIN_DISCOUNT` / `AUTOPILOT_MIN_DISCOUNT_EXPENSIVE` / `AUTOPILOT_EXPENSIVE_FROM` | `20` / `15` / `300` | Descuento mínimo, y el que se pide desde ese precio anterior |
| `AUTOPILOT_MAX_DISCOUNT` | `50` | Descuento máximo, incluido |
| `AUTOPILOT_MIN_PRICE` | `12` | Precio mínimo en euros |
| `AUTOPILOT_REPEAT_DAYS` | `7` | Días sin repetir producto |
| `AUTOPILOT_SIMILAR_HOURS` | `24` | Horas sin repetir marca y tipo de producto, contando lo manual, de `0` a `720`; `0` = sin esta regla. Fuera de ese rango, la aplicación no arranca |
| `AUTOPILOT_START_HOUR` / `AUTOPILOT_END_HOUR` | `8` / `24` | Horario, hora de España |
| `AUTOPILOT_MANUAL_GAP_MINUTES` | `15` | Hueco con lo programado a mano |
| `AUTOPILOT_STOCK_FOR_15` / `AUTOPILOT_STOCK_FOR_30` | `16` / `8` | Chollos en cola para publicar cada 15 o 30 min; con menos, cada 60 |
| `AUTOPILOT_AMAZON_DAILY_LIMIT` / `AUTOPILOT_DISCOVERY_DAILY_LIMIT` | `600` / `450` | Llamadas a Amazon al día, y cuántas puede gastar la búsqueda |
| `AUTOPILOT_TARGETS_PER_RUN` / `AUTOPILOT_PAGES_PER_TARGET` | `6` / `2` | Búsquedas por ronda y páginas de cada una |
| `AUTOPILOT_TEST_MAX_POSTS` / `AUTOPILOT_TEST_INTERVAL_MINUTES` | `10` / `30` | Mensajes por prueba y minutos entre ellos |
| `AUTOPILOT_AI_MODEL` | `gpt-6-luna` | Redacción; usa `OPENAI_API_KEY` |
| `AUTOPILOT_AUTHOR_ID` | (vacío) | Autor en la web; vacío = `BLOG_AUTOPUBLISH_AUTHOR_ID` |
| `WHATSAPP_AUTO_DAILY_TOTAL` / `FACEBOOK_AUTO_DAILY_TOTAL` / `INSTAGRAM_AUTO_DAILY_TOTAL` | `30` / `30` / `45` | Publicaciones del día a partir de las que esa red deja de aceptar automáticas; `0` = sin tope |

> **Leyenda**: ✅ = la app no arranca sin ella · ⚠️ = la app arranca
> pero el endpoint concreto falla cuando se invoca.

---

## ⚛️ Frontend (`buenchollo-web/.env.local`)

| Variable | Obligatoria | Descripción |
|---|---|---|
| `VITE_SUPABASE_URL` | ✅ | URL del proyecto Supabase |
| `VITE_SUPABASE_PUBLISHABLE_KEY` | ✅ | **anon key** (pública por diseño). 🚨 **NUNCA** la service_role |
| `VITE_API_URL` | ✅ | Base de `buenchollo-api` sin `/v1` final. Dev: `http://localhost:8000` |
| `VITE_SENTRY_DSN` | — | DSN público opcional para errores del navegador; vacío desactiva Sentry frontend |
| `LOCAL_API_PROXY_TARGET` | — | Solo en desarrollo: destino al que Vite reenvía `/nas-api` |

> ⚠️ **Importante**: las variables `VITE_*` se embeben en el JavaScript
> del cliente al hacer `npm run build`. **Cualquier valor que pongas
> aquí es público**. Si filtraras la service_role key aquí, cualquier
> visitante podría hacer bypass de RLS.

---

## ⚙️ CI (GitHub Actions)

El workflow `.github/workflows/ci.yml` usa **valores dummy** para los
tests E2E, porque el cliente Supabase tira al construirse si faltan:

```yaml
env:
  VITE_SUPABASE_URL: https://dummy.supabase.co
  VITE_SUPABASE_PUBLISHABLE_KEY: dummy-anon-key-for-tests
  VITE_API_URL: http://localhost:9999
```

> 💡 Esto permite que `getSession()` devuelva `null` (no hay nada en
> localStorage del runner) y los tests del guard de admin
> (`/admin → /login`) funcionen sin necesitar un Supabase real.

---

## 🔁 Separación dev/prod

```
┌─────────────────────────────────────────────────────────┐
│  Variable          │  Dev local         │  Producción  │
├─────────────────────────────────────────────────────────┤
│  APP_ENV           │  local             │  production  │
│  LOG_LEVEL         │  INFO o DEBUG      │  INFO  ⚠️    │
│  CORS_ORIGINS      │  localhost:8080    │  dominio  ⚠️ │
│  DATABASE_URL      │  Postgres local    │  Supabase    │
│  SUPABASE_KEY      │  ver LOCAL-ENV.md  │  service_role│
│  SENTRY_DSN        │  (vacío)           │  opcional    │
│  VITE_API_URL      │  localhost:8000    │  dominio     │
└─────────────────────────────────────────────────────────┘
```

> 🚨 **`LOG_LEVEL=DEBUG` en producción** filtraría info sensible.
> Con `APP_ENV=production` y `CORS_ORIGINS=*` la API no arranca.

---

## 🚫 Qué NUNCA se sube al repo

El `.gitignore` excluye:

```
*.env (excepto *.env.example)
.env.local, .env.*.local
buenchollo-web/coverage/
buenchollo-web/playwright-report/
buenchollo-web/test-results/
node_modules/, .venv/, dist/
.pytest_cache/, .mypy_cache/, .ruff_cache/
```

### ✅ Verificación pre-commit

```bash
git ls-files | grep -iE "\.env$|\.env\..*local$"
# debe estar vacío
```

### 🛡️ Doble defensa en CI

El job `security-audit` del CI ejecuta **gitleaks** sobre los commits de
cada push o PR, no sobre todo el historial. Si se cuela un secreto, el CI rompe y lo verás
en el run.

---

## 🔄 Rotación de claves

Si una clave se filtra (incluso por accidente):

```
1. 🚨 Revocar y regenerar en el proveedor (Supabase, Amazon, OpenAI, Telegram)
       │
       ▼
2. 🔄 Actualizar .env en el NAS
       │
       ▼
3. 🐳 Reiniciar contenedor
       │
       ▼
4. 🔍 Verificar con git log:
       git log --all -p -S "<fragmento>"
       │
       ▼
5. ❗ Si llegó a git → git filter-repo + force-push + notificar
```

> 📚 Plan completo de respuesta en
> [`07 · Seguridad → Respuesta a incidentes`](07-security.md).

---

<p align="center">
  <a href="03-project-structure.md">← Anterior: Estructura</a> ·
  <a href="00-index.md">Índice</a> ·
  <a href="05-development-workflow.md">Siguiente: Flujo de desarrollo →</a>
</p>
