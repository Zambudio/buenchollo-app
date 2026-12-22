# Mensajero de Telegram: inicio de sesión y prueba

Sirve para averiguar si tu cuenta puede pasar un mensaje del chat de admin a otro canal **sin perder los
iconos animados y sin que aparezca el remitente**. En esta fase solo hay una prueba: nada se publica solo y la
herramienta se niega a escribir en el canal principal.

Diseño y siguientes pasos: [`2026-12-22-mensajero-telegram-design.md`](../superpowers/specs/2026-12-22-mensajero-telegram-design.md).

> **La sesión da acceso a toda tu cuenta de Telegram.** Se guarda en tu PC, fuera del proyecto y con permisos solo
> para tu usuario de Windows. No la copies, no la subas a ningún sitio y no compartas nunca el código que te envía Telegram.

## Antes de empezar

- Tu cuenta tiene que tener **Telegram Premium**. Sin él, los iconos se pierden al publicar en un canal.
- En Telegram, crea un **canal privado de prueba** (*Nuevo canal* > *Canal privado*) donde solo estés tú. Tiene que ser
  un **canal, no un grupo**: en un grupo siempre se ve quién escribe y la herramienta lo rechaza.
- Todo se hace en **PowerShell**: menú Inicio, escribe `PowerShell` y ábrelo. Copia cada comando, pégalo con el botón
  derecho y pulsa Intro. En otras terminales la herramienta puede negarse a pedirte los datos.

## 1. Conseguir api_id y api_hash

1. Entra en <https://my.telegram.org> con tu teléfono. El código llega a la aplicación de Telegram.
2. Abre **API development tools**.
3. Rellena *App title* y *Short name* con lo que quieras (por ejemplo, `mensajero`), elige *Desktop* y crea la aplicación.
4. Deja la página abierta: necesitas **api_id** (un número) y **api_hash** (letras y números). Trátalos como una contraseña.

## 2. Preparar la herramienta (una vez)

La herramienta va en una **carpeta propia**, `Z:\IA\02_Proyectos\WEB-Buenchollo\mensajero-telegram`. No uses ni cambies la que está al
lado, `BuenCholloTech`: es la copia que ejecuta la web en producción. Necesitas tener conectada la unidad `Z:` (el NAS).

**Solo el archivo de sesión queda fuera de `Z:`**, en una carpeta de tu usuario de Windows que la herramienta crea sola: da acceso a tu
cuenta, y en el NAS quedaría al alcance de otros equipos y usuarios y de sus copias.

**2.1. Comprueba que tienes Git y Python.** Cada comando debe responder con un número de versión; Python, 3.11 o posterior:

```powershell
git --version
py --version
```

Si alguno responde que «no se reconoce», instálalo, **cierra PowerShell, vuelve a abrirlo** y repite la comprobación:

```powershell
winget install --id Git.Git -e
winget install --id Python.Python.3.13 -e
```

**2.2. Descarga la herramienta.** Puede tardar unos minutos, porque escribe en el NAS, y no pide usuario ni contraseña:

```powershell
git clone --depth 1 --branch Zambudio/mensajero-telegram https://github.com/Zambudio/buenchollo-app.git "Z:\IA\02_Proyectos\WEB-Buenchollo\mensajero-telegram"
```

Si dice `Remote branch ... not found`, la rama ya se ha integrado: repite el comando con `develop` en lugar de
`Zambudio/mensajero-telegram`. Si dice `already exists and is not an empty directory`, ya la tenías descargada: sigue con el 2.3.

**2.3. Entra en la carpeta e instala lo necesario** (también tarda un poco):

```powershell
cd "Z:\IA\02_Proyectos\WEB-Buenchollo\mensajero-telegram\telegram-mensajero"
py -m venv .venv
.\.venv\Scripts\python -m pip install --require-hashes -r requirements.txt
```

Está listo cuando aparece `Successfully installed ... telethon-1.46.0`. Puedes ignorar dos avisos: `Actual
environment location may have moved`, normal en una unidad de red, y el de una versión nueva de `pip`.

> **Cada vez que abras una ventana nueva de PowerShell**, vuelve primero a la carpeta:
> `cd "Z:\IA\02_Proyectos\WEB-Buenchollo\mensajero-telegram\telegram-mensajero"`. Si un comando dice que no encuentra `.\.venv\Scripts\python`, es que falta este paso.

## 3. Iniciar sesión (una vez)

En la carpeta del paso 2.3:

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

Las últimas líneas, «Sirve para publicar», resumen el resultado. Si «Muestra remitente» dice **«no se sabe»**, la herramienta
no puede asegurarlo: no lo des por bueno. **Mira también los dos mensajes en el móvil** y comprueba
que los iconos se mueven y que no aparece tu nombre. Después puedes borrarlos a mano.

Si no indicas canal de prueba, el destino es *Mensajes guardados*. Vale para ver que todo funciona, pero **no para
decidir**: ahí cualquiera puede usar iconos animados, aunque no tenga Premium, y el resultado sale como «sin decidir».

<details>
<summary>Para no escribir los datos cada vez</summary>

Se leen de estas variables si existen. Defínelas solo en la ventana abierta, no en un archivo del proyecto. Ojo:
PowerShell guarda en su historial los comandos que escribes, también los valores.

| Variable | Contenido |
|---|---|
| `TELEGRAM_API_ID`, `TELEGRAM_API_HASH` | Los de my.telegram.org |
| `MENSAJERO_ORIGEN` | Enlace de invitación (o @nombre) del chat de admin |
| `MENSAJERO_DESTINO_PRUEBA` | Enlace de invitación del canal privado de prueba |
| `MENSAJERO_SESION` | Otra ruta para la sesión, terminada en `.session` y en una carpeta de este PC solo para ella, nunca en `Z:` |

</details>

## Si algo falla

| Mensaje | Qué hacer |
|---|---|
| «Telegram pide esperar N segundos» | Espera ese tiempo antes de repetir. Insistir puede alargarlo |
| «No se sabe si ha llegado» | Mira el canal de prueba antes de repetir: puede que el mensaje esté |
| «Enviado, pero no se ha podido comprobar» | El mensaje **ya está** en el canal de prueba: míralo ahí. Si repites, se envía otra vez |
| «Telegram ha limitado la cuenta o cerrado la sesión» | No repitas la prueba. Escribe a [@SpamBot](https://t.me/SpamBot) en Telegram, que dice si hay un límite |
| «El destino de prueba tiene que ser un canal, no un grupo» | Crea un canal privado y usa su enlace |
| «El enlace del mensaje es de otro chat» | Copia el enlace del mensaje desde el chat de admin |
| «Tu cuenta no está en ese chat» | El enlace es de otro chat o tu cuenta no ha entrado en él |
| «Ese mensaje no tiene iconos animados» | Elige un mensaje del chat de admin que sí los muestre |
| «La sesión ya no vale» | Repite el paso 3 |

## Revocar el acceso

Hazlo si no vas a seguir, si pierdes el PC o ante cualquier duda:

1. En Telegram: **Ajustes > Dispositivos > BuenCholloTech mensajero > Cerrar sesión**. Desde ese momento el archivo no sirve.
2. Borra la carpeta `C:\Users\<tu usuario>\.buenchollo-mensajero`. Si ya no vas a usar la herramienta, borra también
   `Z:\IA\02_Proyectos\WEB-Buenchollo\mensajero-telegram`.

## Qué puede hacer la herramienta con tu cuenta

El archivo de sesión permite todo; el código, no. La prueba solo lee el mensaje que le indicas en el chat de admin y los
dos que ella misma crea, y solo escribe en el destino de prueba. No lista tus chats, no recibe sus mensajes, no entra en
ninguno y no borra nada. Cualquier otra petición de la prueba se bloquea antes de llegar a Telegram (`mensajero/gateway.py`).

Fuera de ese control quedan el inicio de sesión y lo que la librería pide por su cuenta para conectar: si la sesión vale, quién
eres y, **solo al iniciar sesión**, una puesta al día del estado de la cuenta en la que Telegram puede incluir mensajes recientes de
otros chats. La herramienta no los lee, no los muestra ni los guarda.
