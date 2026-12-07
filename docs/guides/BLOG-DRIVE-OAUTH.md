# Autorizar Google Drive para el publicador del blog

Guía paso a paso, **una sola vez**, para que el publicador automático del blog
([`BLOG-AUTOPUBLICADOR.md`](BLOG-AUTOPUBLICADOR.md)) pueda leer las carpetas «BLOG Buenchollo/Sin publicar» y
«Publicados» y mover entre ellas lo que publica.

Al terminar, el `.env` del NAS tiene `GOOGLE_DRIVE_CLIENT_ID`, `GOOGLE_DRIVE_CLIENT_SECRET` y
`GOOGLE_DRIVE_REFRESH_TOKEN`. Los escribe el propio comando, sin mostrarlos. **No los pegues en ningún chat ni
los subas a git.**

Tiempo: unos 10 minutos. Necesitas la cuenta de Google **dueña de las carpetas del blog** y el PC con acceso
a la unidad `Z:` del NAS.

---

## 1. Crear el cliente OAuth en Google Cloud

1. Entra en <https://console.cloud.google.com> con la cuenta dueña de las carpetas.
2. Arriba, en el selector de proyectos: **Nuevo proyecto** → nombre `BuenCholloTech Blog` → **Crear**. Si ya
   tienes un proyecto para BuenCholloTech, puedes usar ese.
3. **APIs y servicios → Biblioteca** → busca **Google Drive API** → **Habilitar**.
4. **APIs y servicios → Pantalla de consentimiento de OAuth** (en la consola nueva se llama **Google Auth
   Platform**):
   - Si te lo pide, **Comenzar**: nombre de la aplicación `BuenCholloTech Blog`, tu correo como correo de
     asistencia, público **Externo**, tu correo como contacto, aceptar y **Crear**.
   - En **Público** (*Audience*), estado de publicación: pulsa **Publicar aplicación** y confirma, para que quede
     **En producción**.
     > ⚠️ Importante: si se queda «En pruebas», Google invalida el token a los **7 días** y el publicador dejaría
     > de funcionar sin avisar.
   - No hace falta verificar la aplicación ni añadir permisos aquí: el comando pide el permiso de Drive al
     autorizar.
5. **Clientes** (o **APIs y servicios → Credenciales**) → **Crear cliente** (o **Crear credenciales → ID de
   cliente de OAuth**):
   - Tipo de aplicación: **App de escritorio**.
   - Nombre: `Publicador del blog`.
   - **Crear** → en la ventana que aparece, **Descargar JSON**. Se descarga un fichero
     `client_secret_….json`: es secreto, guárdalo de momento en *Descargas*.

## 2. Ejecutar la autorización en el PC

En una terminal (PowerShell), dentro de la carpeta `buenchollo-api` de tu copia del repositorio, con una versión
que incluya este publicador (rama `main` una vez fusionado):

```powershell
.\.venv\Scripts\activate
python scripts/blog_autopublish.py authorize-drive `
  --client-file "$env:USERPROFILE\Downloads\client_secret_XXXX.json" `
  --write-env "Z:\IA\02_Proyectos\WEB-Buenchollo\BuenCholloTech\buenchollo-api\.env"
```

Cambia `client_secret_XXXX.json` por el nombre real del fichero descargado. `--write-env` es el `.env` que usa
la API en el NAS. Si el comando dice que no existe, revisa la ruta antes de seguir; nunca crea uno nuevo.

1. Se abre el navegador. Entra con la **cuenta dueña de las carpetas del blog**.
2. Google avisará de que **«Google no ha verificado esta aplicación»**. Es normal: es tu propia aplicación.
   Pulsa **Configuración avanzada → Ir a BuenCholloTech Blog (no seguro)**.
3. Acepta el acceso a **Google Drive** y pulsa **Continuar**.
4. El navegador muestra «Listo. Ya puedes cerrar esta pestaña.» y la terminal:
   `Listo: credenciales de Google Drive guardadas en Z:\…\.env (no se muestran).`

## 3. Después

- Borra el `client_secret_….json` de *Descargas* o guárdalo en tu gestor de contraseñas. No lo dejes en el repo.
- Avisa al agente o coordinador de que está hecho, **sin pegar ningún valor**. El despliegue en el NAS
  reinicia la API para que lea el `.env`.
- Para comprobarlo tras el despliegue: `python scripts/blog_autopublish.py run-job` o los logs del scheduler
  (`Publicador del blog: …`).

## Problemas frecuentes

| Mensaje | Qué hacer |
|---|---|
| `Google no devolvió refresh token` | Ya habías autorizado antes. Quita el acceso en <https://myaccount.google.com/permissions> (BuenCholloTech Blog) y repite el paso 2. |
| `redirect_uri_mismatch` o `invalid_client` | El cliente no es de tipo **App de escritorio**: crea uno nuevo de ese tipo (paso 1.5). |
| `Address already in use` | Otro programa usa el puerto 8765: añade `--port 8766`. |
| `access_denied` / «Acceso bloqueado» | La pantalla de consentimiento sigue «En pruebas» y tu cuenta no está entre los usuarios de prueba: publícala (paso 1.4). |
| El publicador deja de leer Drive a la semana | La app estaba «En pruebas»: publícala y repite el paso 2. |

## Seguridad

- El permiso es `drive` completo: hay que leer las carpetas y moverlas. Lo puedes revocar en cualquier momento
  en <https://myaccount.google.com/permissions>; después hay que repetir esta guía.
- El secreto no debe aparecer en el historial de la terminal: usa `--client-file`. Si usas `--client-id`, el
  comando pide el secreto sin mostrarlo.
- El `.env` del NAS está excluido del sync de Synology Drive y fuera de git.
