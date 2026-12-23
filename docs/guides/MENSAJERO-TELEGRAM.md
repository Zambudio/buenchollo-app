# Mensajero de Telegram: autorizar tu cuenta

Averigua si tu cuenta puede pasar un mensaje a un canal **sin perder los iconos animados y sin que aparezca quién lo envía**.
La herramienta lo hace todo menos lo que Telegram solo te deja hacer a ti: autorizar tu cuenta. No publica nada en el canal principal.

## Lo que haces tú

1. Haz doble clic en **Autorizar mensajero de Telegram**, en el Escritorio. Espera menos de un minuto.
2. Se abre la página de Telegram. Entra con tu teléfono y el código que te llega a la aplicación. Si te pide crear una aplicación,
   escribe `mensajero` en los dos primeros campos y pulsa *Create application*. Cuando veas **api_id** y **api_hash**, copia
   toda la página (`Ctrl+A` y `Ctrl+C`), vuelve a la ventana y pulsa Intro. La herramienta borra después lo copiado; si no puede
   confirmarlo, te dice cómo borrarlo con `Windows + V`.
3. Escanea el código QR con el móvil: **Telegram > Ajustes > Dispositivos > Vincular dispositivo**.
4. Solo si tienes contraseña de verificación en dos pasos, escríbela en la ventana. No se ve al escribir.

Al acabar dice «Ya está». Si algo se corta o cierras la ventana, **vuelve a hacer doble clic**: sigue donde se quedó.
Nadie te pedirá claves, códigos ni contraseñas por chat.

Hace falta **Telegram Premium**. Si no lo tienes, la herramienta lo dice y no crea ni envía nada.

## Deshacerlo

1. **Cerrar la sesión**: Telegram > Ajustes > Dispositivos > *BuenCholloTech mensajero* > Cerrar sesión.
2. **Borrar el canal**: abre *Prueba de iconos BuenCholloTech* > Información > Eliminar canal.
3. **Borrar lo guardado en el PC**: la carpeta `C:\Users\<tu usuario>\.buenchollo-mensajero` y el acceso directo del Escritorio.

---

## Para quien mantiene la herramienta

El resto no hace falta para usarla. Diseño: [`2026-12-22-mensajero-telegram-design.md`](../superpowers/specs/2026-12-22-mensajero-telegram-design.md).

**Entregar el acceso directo**, solo con el commit ya revisado y subido a GitHub. Desde una copia del repo en el disco local, no desde `Z:`:

```powershell
py -I telegram-mensajero\crear_acceso.py <commit completo de 40 caracteres>
```

Lo deja en el Escritorio. Cada vez que se abre, descarga ese commit exacto a la carpeta temporal del usuario, instala las dependencias
fijadas con hash, ejecuta y borra la copia. Si cambia el código, hay que crearlo otra vez con el commit nuevo.

**Por qué no se ejecuta desde `Z:`**: «Todos» puede escribir ahí, y restringir solo `mensajero-telegram` no basta, porque los permisos de la
carpeta superior dejan borrarla o sustituirla. El código sigue en `Z:\IA\02_Proyectos\WEB-Buenchollo\mensajero-telegram`; el acceso
directo no, porque quien lo cambiara ejecutaría lo que quisiera con la sesión del dueño.

**Lo que se guarda**, en `C:\Users\<usuario>\.buenchollo-mensajero` y solo accesible para ese usuario (nunca en el NAS: da acceso a la cuenta):

| Archivo | Contenido |
|---|---|
| `mensajero.session` | La sesión: da acceso a toda la cuenta |
| `mensajero.session.invalida` | Solo si Telegram dejó de reconocer una sesión: se aparta y se pide otro QR |
| `claves.json` | api_id y api_hash |
| `estado.json` | Por dónde va la prueba y qué canal ha creado. Bórralo para repetirla; el canal anterior se queda y hay que borrarlo a mano |
| `informe.txt` | El resultado, **sin datos personales**: es lo único que hay que leer para seguir |

**Qué puede hacer con la cuenta.** La sesión lo permite todo; el código, no. `mensajero/gateway.py` bloquea cualquier petición que no sea
crear su canal privado, escribir en él y releer sus propios mensajes. Si el canal guardado tiene nombre público, es un grupo, no lo creó
esta cuenta, ha cambiado de título o tiene más miembros, no lo usa y crea otro. Si se corta la creación, busca un canal con ese nombre exacto antes de crear otro.
Fuera de ese control quedan el inicio de sesión y lo que Telethon pide para conectar. Durante el inicio de sesión, y solo entonces, recibe
avisos de la cuenta, que pueden incluir mensajes nuevos de otros chats: no los lee, no los muestra ni los guarda.
