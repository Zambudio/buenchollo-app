# 🌅 01 · Overview

> **TL;DR** · BuenCholloTech es una plataforma web tipo comunidad
> para chollos tecnológicos: web, Telegram, Instagram, Facebook, WhatsApp y
> alertas. Los chollos los elige el admin con autocompletado desde Amazon,
> los proponen los usuarios (y el admin los modera) o los selecciona la
> publicación automática.

---

## 🎯 ¿Qué es BuenCholloTech?

Plataforma web para **publicar, gestionar y automatizar chollos
tecnológicos** (electrónica, gadgets, periféricos). Más que un
agregador: el admin decide qué se publica o con qué filtros sale lo
automático, los usuarios votan y comentan, y el sistema avisa con
**alertas personalizadas** y en el **canal de Telegram**.

---

## 🔥 ¿Qué problema resuelve?

```
┌─────────────────────────────────────────────────┐
│  Las ofertas tech buenas viven dispersas        │
│  (Amazon, foros, canales cerrados)              │
│  y se pierden antes de que un usuario           │
│  interesado las vea.                            │
└─────────────────────────────────────────────────┘
                       │
                       ▼
┌─────────────────────────────────────────────────┐
│  BuenCholloTech centraliza:                     │
│                                                 │
│  ✅ Selección del admin y publicación automática│
│  ✅ Descubrimiento por categorías y búsqueda    │
│  ✅ Alertas por keyword/categoría/precio        │
│  ✅ Publicación automatizada en Telegram con IA │
│  ✅ Histórico de precios propio (y Keepa)       │
└─────────────────────────────────────────────────┘
```

---

## 🧱 Módulos principales

La lista de módulos del backend, con lo que hace cada uno, está en
[`CLAUDE.md`](../../CLAUDE.md#arquitectura-del-backend-buenchollo-api). Es la
única: al añadir o quitar un módulo, se actualiza ahí.

---

## 👥 Roles de usuario

```
┌──────────────┐        ┌──────────────┐        ┌──────────────┐
│  👤 Anónimo  │        │ 🔑 Registrado│        │ 🛠️ Admin     │
│              │        │              │        │              │
│ Ver feed     │   →    │  + votar     │   →    │  + CRUD      │
│ Ver detalle  │ login  │  + comentar  │  rol   │  + IA copy   │
│ Buscar       │ Google │  + favoritos │  admin │  + Telegram  │
│              │        │  + alertas   │        │  + audit log │
│              │        │  + proponer  │        │  + moderar   │
└──────────────┘        └──────────────┘        └──────────────┘
```

---

## 🔄 Flujo general

```
1. 👤  Anónimo llega a /                              [home con feed]
        │
        ▼
2. 👆  Click en card → /chollo/{slug}                 [detalle]
        │
        ▼
3. 🔐  Login Google                                   [Supabase OAuth]
        │
        ▼
4. 🔔  Usuario crea alerta · vota · comenta · favorito
        │
        ▼
5. 🛠️  Admin pega URL Amazon/link.amazon → autocomplete + IA [/admin/chollos]
        │
        ├─ 🎯 AlertMatcher dispara notificaciones
        ├─ 📋 admin_audit_log registra la acción
        └─ ✈️ Publicación opcional en Telegram y las demás redes
        │
        ▼
6. ⏰  Scheduler dedicado                            [contenedor propio]
        ├─ Marca chollos expirados
        ├─ Publica programados en web/Telegram
        ├─ Ejecuta revisión periódica de precios
        ├─ Busca y publica chollos automáticos (/admin/automatico)
        └─ Aplica retención de analítica

7. 🙋  Usuario registrado propone un chollo         [/publicar]
        │
        ├─ check-link: ASIN, duplicado, prefill Amazon y tag propio
        ├─ imágenes subidas/pegadas/importadas → WebP en Storage
        ▼
   Admin revisa en /admin/propuestas → aprueba (se crea el chollo
   con autor visible) o rechaza con motivo; el autor recibe correo
   y notificación. Sus chollos: /mis-chollos

8. 📊  Analítica first-party                         [/admin/analitica]
        ├─ Atribuye buscadores, Telegram, referencias y directo
        ├─ Cuenta lecturas únicas del blog
        └─ Permite excluir el navegador del administrador
```

---

## 🏗️ Pirámide del sistema

```
┌────────────────────────────────────────────────────────────┐
│  ⚛️ buenchollo-web                                          │
│  React 19 + TS strict + TanStack Router/Query              │
└──────────────────────────┬─────────────────────────────────┘
                           │  🔒 HTTPS · JWT en Authorization
                           ▼
┌────────────────────────────────────────────────────────────┐
│  🐍 buenchollo-api                                          │
│  FastAPI · Clean Architecture pragmática                   │
└──┬───────────┬───────────┬───────────┬─────────────┬───────┘
   ▼           ▼           ▼           ▼             ▼
┌──────┐  ┌────────┐  ┌────────┐  ┌────────┐   ┌──────────┐
│  🔐  │  │  💾    │  │  📦    │  │  🤖    │   │  ✈️      │
│Supab.│  │Supab.  │  │Amazon  │  │OpenAI  │   │Telegram  │
│Auth  │  │ DB+RLS │  │Creators│  │ GPT-6  │   │  Bot     │
└──────┘  └────────┘  └────────┘  └────────┘   └──────────┘
```

Más detalle en [`03 · Estructura del proyecto`](03-project-structure.md).

---

## 📚 Documentos hermanos

- [02 · Instalación y setup](02-installation-and-setup.md)
- [03 · Estructura del proyecto](03-project-structure.md)
- [04 · Configuración (env vars)](04-configuration.md)
- [05 · Flujo de desarrollo](05-development-workflow.md)
- [06 · Testing y calidad](06-testing-and-quality.md)
- [07 · Seguridad](07-security.md)
- [08 · Despliegue](08-deployment.md)
- [09 · Troubleshooting](09-troubleshooting.md)
- [10 · Deuda técnica](10-technical-debt.md)
- [11 · Estado actual verificado](11-current-state.md)
- [12 · Auditoría técnica 2026-11](12-auditoria-tecnica-2026-11.md)
- [13 · SEO y búsqueda con IA](13-seo.md)

---

<p align="center">
  <a href="00-index.md">← Índice</a> ·
  <a href="02-installation-and-setup.md">Siguiente: Instalación y setup →</a>
</p>
