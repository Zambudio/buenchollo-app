# 🛡️ Security Policy — BuenCholloTech

> **TL;DR** · Si encuentras una vulnerabilidad, escribe a
> `contacto@buenchollotech.com` con asunto `[SECURITY] ...` antes de
> divulgarla públicamente. Respuesta en < 7 días.
>
> 📚 Política operativa completa y controles aplicados:
> [`docs/project/07 · Seguridad`](docs/project/07-security.md).
> Hallazgos de la auditoría OWASP resumidos en el mismo capítulo.

---

## 📦 Versiones soportadas

| Versión | Soporte de seguridad |
|---|---|
| 🟢 Rama `main` (lo que está en producción) | ✅ Soporte activo |
| 🔴 Etiquetas y versiones anteriores | ❌ Sin soporte |

---

## 🚨 Cómo reportar una vulnerabilidad

> ⚠️ **NO abras un issue público** ni hagas pull request describiendo
> el problema.

```
1. 📧 Email a contacto@buenchollotech.com
        │
        │  Asunto: [SECURITY] BuenChollo — <título corto>
        │
        ▼
2. 📝 Incluye:
        ├── El problema y dónde se encuentra
        ├── Pasos para reproducir
        ├── PoC mínima (si es posible)
        └── Tu evaluación del impacto
        │
        ▼
3. ⏱️ Compromiso de respuesta:
        ├── 📬 Respuesta inicial en < 7 días
        ├── 🔧 Fix coordinado antes de divulgación pública
        └── 🙏 Reconocimiento al reporter si se acepta divulgación
```

---

## ✅ Qué consideramos vulnerabilidad

Cualquiera de los siguientes en cualquier capa del sistema (backend,
frontend, CI/CD, despliegue):

- 🔓 Bypass de **autenticación** o **autorización**
- 💉 Inyecciones (SQL, XSS, command injection, SSRF)
- 🔑 Exposición de credenciales o datos privados
- 📦 Vulnerabilidades en dependencias de producción no detectadas por
  `pip-audit` o `npm audit`
- 🔒 Bypass de RLS de Supabase
- 📝 Fugas de información sensible en logs o errores

## ❌ Qué NO consideramos vulnerabilidad

- 🛠️ Vulnerabilidades en dependencias de **desarrollo**
  (`wrangler`, `miniflare`, etc.) que no se usan para deploy
- 🤔 Avisos **teóricos** sin prueba de explotación
- 📋 Limitaciones documentadas como **deuda asumida** en
  [`docs/project/10-technical-debt.md`](docs/project/10-technical-debt.md)
- ⏱️ Rate limit alcanzado tras intentos legítimos

---

## 🎯 Buenas prácticas si despliegas tu propia instancia

> Si despliegas tu propia copia de BuenCholloTech:

```
✅ Repasa «Estado de seguridad en producción» en docs/project/07
✅ Activa 2FA TOTP en tu cuenta de Supabase del admin
✅ Nunca subas el .env al repositorio
✅ Mantén deps actualizadas vía Dependabot (semanal en CI)
✅ Revisa los reportes del job security-audit en cada release
```

---

> 🕒 *Última actualización: 2026-12-24.*
