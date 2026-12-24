# Facebook: publicación automática en la página

> Código: `buenchollo-api/app/modules/facebook/`. Mismo patrón que Instagram ([INSTAGRAM.md](INSTAGRAM.md)):
> suscriptor de `DealPostPublished` en el bus de eventos, cola en BD y job del scheduler.
>
> Decisión: [ADR-025](../adr/ADR-025-publicacion-pagina-facebook.md).
>
> **Estado:** activo desde el 2026-11-26 en la página «Buenchollo Tech». Primer post: HyperX Cloud III S.

Cada chollo que sale en los canales de Telegram de `FACEBOOK_CHANNELS` (panel o programado) se publica también
en la página **Buenchollo Tech** (id de la API `1407115035828198`; el de la URL del perfil, 61596676873757, no sirve): la misma imagen (tarjeta de oferta) y el texto adaptado.

## Cómo funciona

1. Telegram emite `DealPostPublished`; el suscriptor (`application/subscriber.py`) comprueba el canal y que ese
   chollo no se haya encolado en las últimas 24 h (salvo que se [repita a propósito](INSTAGRAM.md#repetir-un-chollo)), y deja el post en `facebook_posts` (texto y JPEG). Nunca bloquea ni hace fallar Telegram.
2. El job `publish_facebook_queue` (scheduler, cada 5 min), si hay pendientes, pide el token de la página
   (`GET /{page_id}?fields=name,access_token`) con el del usuario del sistema y sube cada foto con su texto
   (`POST /{page_id}/photos`, multipart: no hace falta URL pública).
3. Errores: hasta 5 intentos o 24 h; después queda en `error` y llega un `AdminAlert` al canal Admin. Si la
   conexión se corta al publicar, o contesta un 5xx que no es de la Graph API, se da por publicada y se avisa para
   revisarla (no se arriesga un duplicado). Lo de un chollo que ya ha caducado se descarta y se avisa. Token inválido o sin permisos: la cola se para y se avisa (como mucho cada 12 h).

### Texto (`domain/text.py`)

- Emojis estándar: 🍄 → 🔥, ✏️ → 📝, ⚠️ → ⏰ (y 💶/💰 → 🏷️/💸 si el post salió sin tarjeta).
- **Se conserva el enlace de compra (🛒)**: en Facebook se puede pulsar.
- La línea de la web pasa a `🌐 Todos los chollos en nuestra web: https://buenchollotech.com/facebook`
  (redirige con `utm_source=facebook`; la analítica lo cuenta como fuente **Facebook**, también el referer
  `facebook.com`).
- Aviso de afiliación (`FACEBOOK_DISCLOSURE`) y hashtags: los de categoría más los fijos (`FACEBOOK_HASHTAGS`).

## Configuración en Meta

Se reutiliza lo de Instagram: porfolio «Buenchollotech», app «BuenCholloTech Publicador» y usuario del sistema
`bct-publicador`.

1. Porfolio → Cuentas → **Páginas** → Añadir → «Añadir una página» → Buenchollo Tech.
2. Usuarios del sistema → `bct-publicador` → **Asignar activos** → la página, con control total (o al menos
   «Contenido»).
3. App «BuenCholloTech Publicador» → Casos de uso → añadir **«Administrar todo en tu página»** (permisos
   `pages_manage_posts`, `pages_read_engagement`, `pages_show_list`).
4. `bct-publicador` → **Generar identificador**: la app, caducidad «Nunca», esos tres permisos. Pegarlo en
   `buenchollo-api/.env` del NAS (no en el chat ni en el repo):

```env
FACEBOOK_ENABLED=true
FACEBOOK_PAGE_ID=1407115035828198
FACEBOOK_ACCESS_TOKEN=<token>
FACEBOOK_CHANNELS=main,admin
```

y recrear los contenedores (un `docker restart` **no** recarga el `.env`):
`docker-compose up -d --force-recreate --no-deps buenchollo-api buenchollo-scheduler` (ver [NAS-SSH.md](NAS-SSH.md)). Comprobar con `GET /v1/facebook/status` (admin):
`page.connected: true` y el nombre de la página.

## Variables

| Variable | Por defecto | Uso |
|---|---|---|
| `FACEBOOK_ENABLED` | `false` | Interruptor general (encolar y publicar) |
| `FACEBOOK_ACCESS_TOKEN` | — | Token del usuario del sistema (`EAA…`) con permisos de página |
| `FACEBOOK_PAGE_ID` | — | Id de la página (`1407115035828198`) |
| `FACEBOOK_GRAPH_VERSION` | `v23.0` | Versión de la Graph API |
| `FACEBOOK_CHANNELS` | `main` | Canales de Telegram que cuentan: `main`, `admin` o `main,admin` (en prod, `main,admin`) |
| `FACEBOOK_HASHTAGS` | `chollos ofertas tecnologia` | Hashtags fijos, sin `#` |
| `FACEBOOK_DISCLOSURE` | aviso de afiliado | Línea al pie; vacío = sin aviso |

La tabla `facebook_posts` (migración `20261127120000`, que también añade la fuente `facebook` a la analítica) tiene
RLS sin políticas. El token no se guarda en BD.

## Puesta en marcha (2026-11-26)

1. Código desplegado apagado (PR #122) con la migración `20261127120000`.
2. Página «Buenchollo Tech» añadida al porfolio «Buenchollotech» y asignada a `bct-publicador` (Contenido e Insights).
3. Caso de uso «Administrar todo en tu página» en la app, con `pages_manage_posts` y `pages_read_engagement`.
4. Token nuevo de `bct-publicador` («Nunca», 5 permisos: los 2 de Instagram y los 3 de páginas). Se copió con el botón
   «Copiar» de Meta y del portapapeles al `.env`, sin mostrarlo. Regenerarlo no revoca el de Instagram.
5. Primer post: la última publicación de Telegram (HyperX Cloud III S), encolada a mano con su tarjeta regenerada.

## Web

Los iconos de Facebook, Instagram, Telegram y WhatsApp de la barra de navegación y del pie
(`buenchollo-web/src/components/layout/SocialLinks.tsx`, PR #124) enlazan a los canales propios; las URL están en
`src/lib/site.ts`.
