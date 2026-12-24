# 🧪 Smoke test pre-release — BuenCholloTech

Guion exhaustivo de pruebas manuales para validar un release.

**Cuándo ejecutarlo**: antes de cualquier tag `v*` y tras cambios en
rutas críticas (auth, deals, admin).

**Entorno**: producción (web `https://buenchollotech.com`, API
`https://api.buenchollotech.com`) o local (`http://localhost:8080` y
`http://localhost:8000`, ver [`LOCAL-ENV.md`](LOCAL-ENV.md)).

Cada sección lleva el resultado esperado entre paréntesis. Marca con
✅ / ❌ según resultado.

---

## 0. Pre-flight (backend)

| # | Check | Esperado |
|---|---|---|
| 0.1 | `GET /health` | `200 {"status":"ok"}` |
| 0.2 | `GET /health/ready` | `200` con `db_latency_ms < 500` |
| 0.3 | `GET /v1/deals/latest` | `200` con array de deals |
| 0.4 | `GET /deals/latest` (sin `/v1`) | `404` |
| 0.5 | Headers `X-Request-ID` presente en respuesta | sí, UUID |
| 0.6 | Logs del backend muestran `request_id` en cada línea | sí, JSON estructurado |
| 0.7 | `GET /v1/categories/overview` | `200` con todas las categorías activas, cada una con `active_count`, `max_discount`, `top_deals` (máx. 3) y `cover_image_url` |
| 0.8 | `POST /v1/categories/admin/covers/refresh` sin sesión | `401` |

---

## 1. Home pública (sin login)

- [ ] Carga `/` sin parpadeos. Hero + grid de últimos chollos.
- [ ] Las imágenes de los chollos cargan.
- [ ] Click en una card → navega a `/chollo/<slug>`.
- [ ] Header muestra `[ ACCEDER ]`, no avatar.
- [ ] Footer presente, enlaces funcionan.
- [ ] `/explorar`, `/categorias`, `/contacto` cargan sin error.
- [ ] Búsqueda desde el header con texto → redirige a `/explorar?q=...`.
- [ ] «Buscar en otras tiendas» en `/explorar` devuelve resultados o un aviso claro. Una sola búsqueda: gasta la cuota diaria de Amazon.

## 2. Detalle de chollo

- [ ] Título, precio, descripción visibles.
- [ ] Botón ir a la tienda funciona (target=_blank, rel=noopener).
- [ ] Caja de compartir (ShareBox) muestra enlace y botones.
- [ ] Comentarios cargan. Sin login → "Inicia sesión para comentar".
- [ ] Botón de voto deshabilitado sin login (o redirige a login).
- [ ] Meta tags OG correctos (verifica con view-source).

## 3. Autenticación

- [ ] `/login` muestra botón de Google OAuth.
- [ ] Login con Google redirige a `/` con sesión activa.
- [ ] Header muestra avatar + dropdown.
- [ ] Badge de notificaciones aparece en el icono campana (si hay no leídas).
- [ ] Refrescar la página mantiene la sesión.
- [ ] Cerrar sesión vuelve a estado anónimo.

## 4. Funciones de usuario autenticado

- [ ] `/perfil` muestra datos del usuario.
- [ ] `/favoritos` lista vacía → mensaje claro.
- [ ] Marcar un chollo como favorito → aparece en `/favoritos`.
- [ ] Desmarcar funciona.
- [ ] Comentar en un chollo crea el comentario.
- [ ] Spam: más de 10 comentarios en un minuto → error 429.
- [ ] Votar (positivo/negativo) en un chollo actualiza el contador.

## 5. Alertas

- [ ] `/alertas` muestra alertas del usuario (o vacío).
- [ ] `/alertas/nueva` permite crear alerta con título, keywords, precio.
- [ ] Alerta creada aparece en `/alertas`.
- [ ] Eliminar alerta funciona.

## 6. Notificaciones

- [ ] `/notificaciones` carga (puede estar vacío).
- [ ] Al entrar en `/notificaciones`, el badge del Header baja a 0.
- [ ] Recargar página: badge sigue en 0 si no hay nuevas.
- [ ] Click en una notificación con `link_url` → navega al destino.

## 7. Panel admin (requiere rol admin)

- [ ] `/admin` muestra el dashboard con stats (6 KPIs).
- [ ] Stats reflejan números coherentes con la BD.
- [ ] `/admin/chollos` lista chollos con paginación.
- [ ] Crear chollo desde admin → aparece en home pública.
- [ ] Editar chollo → cambios visibles.
- [ ] Borrar chollo → desaparece.
- [ ] Promoción a Telegram desde panel funciona (TelegramPanel). El destino propuesto es «Canal General (principal…)» y se ve junto a los botones.
- [ ] El panel muestra la «Versión WhatsApp» (sin 🍄, con la web visible), se actualiza al editar el texto de Telegram y «Copiar» / «Compartir en WhatsApp» funcionan (en móvil, imagen + texto). Al publicar llega al canal Admin un segundo mensaje con la versión WhatsApp (enlace `/whatsapp`).
- [ ] `https://buenchollotech.com/whatsapp` redirige a la portada con `utm_source=whatsapp` y la visita sale como «WhatsApp» en Admin → Analítica.
- [ ] `/admin/categorias`, `/admin/tiendas`, `/admin/usuarios` cargan.
- [ ] `/admin/automatico` carga y muestra el modo real (apagado, prueba o en marcha), la cola y las llamadas a Amazon, sin avisos de error. No cambies de modo para probar.
- [ ] Un chollo manual con menos de un 10 % de descuento no se deja publicar; con un 10 % o más, sale en el canal principal.
- [ ] El último chollo del canal principal salió por el mensajero (iconos animados). Si lo publicó el bot, mira [`MENSAJERO-SERVICIO.md`](MENSAJERO-SERVICIO.md).
- [ ] Usuario no admin que accede a `/admin` → redirigido o 403.
- [ ] Audit log: cada acción admin queda registrada con `user_id` y `request_id`
      (verificable vía SQL: `SELECT * FROM admin_audit_log ORDER BY created_at DESC LIMIT 10;`).

## 8. Seguridad

- [ ] Token caducado → frontend pide re-login.
- [ ] Endpoint `/v1/admin/*` sin Bearer → 401.
- [ ] Endpoint `/v1/admin/*` con Bearer de usuario normal → 403.
- [ ] Sentry recibe errores (forzar un error en cualquier endpoint y
      verificar en el dashboard Sentry).
- [ ] CORS: una request desde origen no permitido → bloqueada.

## 9. Robustez frontend

- [ ] `tsc --noEmit` 0 errores.
- [ ] `eslint .` 0 errores (warnings permitidos).
- [ ] Build de producción (`npm run build`) completa sin warnings críticos.
- [ ] Lighthouse en home: Performance > 80, A11y > 90.
- [ ] No errores en consola del navegador en navegación normal.

## 10. Robustez backend

- [ ] `pytest -q` todos verdes.
- [ ] Migraciones limpias: `alembic current` apunta a head.
- [ ] Reinicio del contenedor: `alembic upgrade head` no falla.
- [ ] Tras reiniciar, todas las features de la app siguen operativas.

---

## Resultado del run

| Fecha | Versión | Operador | Veredicto |
|---|---|---|---|
| _YYYY-MM-DD_ | _v1.0.0_ | _Pedro_ | _PASS / FAIL_ |
