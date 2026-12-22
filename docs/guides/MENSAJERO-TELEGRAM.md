# Mensajero de Telegram: inicio de sesión y prueba

Sirve para averiguar si tu cuenta puede pasar un mensaje del chat de admin a otro canal **sin perder los
iconos animados y sin que aparezca el remitente**. En esta fase solo hay una prueba: nada se publica solo y la
herramienta se niega a escribir en el canal principal.

Diseño y siguientes pasos: [`2026-12-22-mensajero-telegram-design.md`](../superpowers/specs/2026-12-22-mensajero-telegram-design.md).

> **La sesión da acceso a toda tu cuenta de Telegram.** Se guarda en tu PC, fuera del proyecto y con permisos solo
> para tu usuario de Windows. No la copies, no la subas a ningún sitio y no compartas nunca el código que te envía Telegram.

## Antes de empezar

- Tu cuenta tiene que tener **Telegram Premium**. Sin él, los iconos se pierden al publicar en un canal.
- En Telegram, crea un **canal privado de prueba** (*Nuevo canal* > *Canal privado*) donde solo estés tú.
- Usa **PowerShell**. En otras terminales la herramienta puede negarse a pedirte los datos.
- Necesitas Python 3.11 o posterior (`py --version`).

## 1. Conseguir api_id y api_hash

1. Entra en <https://my.telegram.org> con tu teléfono. El código llega a la aplicación de Telegram.
2. Abre **API development tools**.
3. Rellena *App title* y *Short name* con lo que quieras (por ejemplo, `mensajero`), elige *Desktop* y crea la aplicación.
4. Deja la página abierta: necesitas **api_id** (un número) y **api_hash** (letras y números). Trátalos como una contraseña.

## 2. Preparar la herramienta (una vez)

En PowerShell, dentro de una copia **local** del proyecto (no la carpeta compartida del NAS, que es la que ejecuta producción):

```powershell
cd telegram-mensajero
py -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
```

## 3. Iniciar sesión (una vez)

```powershell
.\.venv\Scripts\python -m mensajero.login
```

Pide, por este orden, api_id, api_hash, teléfono con prefijo (`+34...`), el código que te llega a Telegram y, si la
tienes activada, la contraseña de verificación en dos pasos. **Nada de lo que escribes se ve en pantalla**: es normal.
Escribe o pega y pulsa Intro.

Al terminar dice «Sesión iniciada» y dónde está el archivo (`C:\Users\<tu usuario>\.buenchollo-mensajero\`). En
Telegram aparece un dispositivo nuevo llamado **BuenCholloTech mensajero**.

## 4. Lanzar la prueba

Necesitas tres enlaces, que se copian desde Telegram:

| Dato | Cómo se obtiene |
|---|---|
| Chat de admin | Información del chat > enlace de invitación (`https://t.me/+...`) |
| Canal de prueba | Lo mismo en tu canal privado de prueba |
| Mensaje | Clic derecho en un chollo **que se vea con los iconos animados** > *Copiar enlace del mensaje* |

Indica el canal de prueba y lanza primero la **simulación**, que no envía nada:

```powershell
$env:MENSAJERO_DESTINO_PRUEBA = "https://t.me/+..."
.\.venv\Scripts\python -m mensajero.probe --mensaje "https://t.me/c/.../..."
```

Vuelve a pedir api_id y api_hash, y el enlace del chat de admin. Si dice que el mensaje tiene iconos animados y que el
destino es el «canal privado de prueba», repite el comando con `--enviar`:

```powershell
.\.venv\Scripts\python -m mensajero.probe --mensaje "https://t.me/c/.../..." --enviar
```

Envía dos mensajes silenciosos al canal de prueba y dice qué conserva cada uno:

- **(a) Reenvío sin autor**: Telegram reenvía el mensaje sin citar al original.
- **(b) Copia**: tu cuenta publica un mensaje nuevo con el mismo texto, iconos y foto.

La última línea, «Sirve para publicar», resume el resultado. **Mira también los dos mensajes en el móvil** y comprueba
que los iconos se mueven. Después puedes borrarlos a mano.

Si no indicas canal de prueba, el destino es *Mensajes guardados*. Vale para ver que todo funciona, pero **no para
decidir**: ahí cualquiera puede usar iconos animados, aunque no tenga Premium.

<details>
<summary>Para no escribir los datos cada vez</summary>

Se leen de estas variables si existen. Defínelas solo en la ventana abierta, no en un archivo del proyecto. Ojo:
PowerShell guarda en su historial los comandos que escribes, también los valores.

| Variable | Contenido |
|---|---|
| `TELEGRAM_API_ID`, `TELEGRAM_API_HASH` | Los de my.telegram.org |
| `MENSAJERO_ORIGEN` | Enlace de invitación (o @nombre) del chat de admin |
| `MENSAJERO_DESTINO_PRUEBA` | Enlace de invitación del canal privado de prueba |
| `MENSAJERO_SESION` | Otra ruta para la sesión, terminada en `.session` y en una carpeta solo para ella |

</details>

## Si algo falla

| Mensaje | Qué hacer |
|---|---|
| «Telegram pide esperar N segundos» | Espera ese tiempo antes de repetir. Insistir puede alargarlo |
| «No se sabe si ha llegado» | Mira el canal de prueba antes de repetir: puede que el mensaje esté |
| «Tu cuenta no está en ese chat» | El enlace es de otro chat o tu cuenta no ha entrado en él |
| «Ese mensaje no tiene iconos animados» | Elige un mensaje del chat de admin que sí los muestre |
| «La sesión ya no vale» | Repite el paso 3 |

## Revocar el acceso

Hazlo si no vas a seguir, si pierdes el PC o ante cualquier duda:

1. En Telegram: **Ajustes > Dispositivos > BuenCholloTech mensajero > Cerrar sesión**. Desde ese momento el archivo no sirve.
2. Borra la carpeta `C:\Users\<tu usuario>\.buenchollo-mensajero`.

## Qué puede hacer la herramienta con tu cuenta

El archivo de sesión permite todo; el código, no. Solo lee el mensaje que le indicas en el chat de admin y los dos que
ella misma crea, y solo escribe en el destino de prueba. No lista tus chats, no recibe sus mensajes, no entra en
ninguno y no borra nada. Cualquier otra petición se bloquea antes de llegar a Telegram (`mensajero/gateway.py`).
