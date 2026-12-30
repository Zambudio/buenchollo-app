# ADR-031: Publicar en el canal principal con la cuenta del dueño

**Fecha**: 2026-12-23 · **Estado**: aceptado, instalado y encendido el 2026-12-23

## Contexto

Un bot no puede poner iconos animados en un **canal**, salvo que compre un nombre adicional en Fragment. La cuenta Premium del dueño sí: la prueba real
del 2026-12-23 conservó iconos, formato y enlaces, sin remitente. El dueño quiere lo mismo en todo lo que sale en el canal principal, también lo automático.

## Decisión

- Un servicio aparte, `buenchollo-mensajero`, tiene la sesión y **solo sabe publicar en el canal principal**. La API le pasa el post ya hecho.
- **Escribe el post; no lo reenvía desde Admin.** Así no necesita leer ese chat ni publicar antes en otro sitio, y es una sola operación.
- **El bot es el respaldo**, y solo publica si es seguro que el mensajero no lo ha hecho ni lo hará.
- **Una duda nunca se repite sola.** El mensajero relee los últimos mensajes del canal principal, solo ese canal y solo para eso. Si está, se confirma.
  Si a los 10 minutos no se ha visto, queda «sin confirmar»: marca en el panel y un aviso privado, y decide el dueño.
- **Durante esos 10 minutos ese producto no sale por ninguna vía**, ni confirmando. Después hay un solo estado final, guardado en la base de datos.
- **Una programada o manual del dueño solo cuenta como publicada si consta que salió** ella, o el mismo producto en los últimos 10 minutos. Si la frena
  una duda sin revisar, queda en error y avisada. Una automática salta ese producto y sigue con otro. A los chollos que vuelven solo los
  frena una duda de los últimos 10 días ([ADR-033](ADR-033-reofertas-a-la-cola-automatica.md)).
- Encargos en `telegram_relays`, con índice único por canal y chollo mientras están abiertos, y un registro propio en el servicio.
- La sesión vive en un volumen de Docker propio. La imagen y el compose llegan desde git por SSH, no desde la carpeta compartida.
- Interruptor `TELEGRAM_RELAY_ENABLED`, apagado por defecto. Parar el contenedor equivale a apagarlo.

## Alternativas

- **Nombre de Fragment para el bot**: sin sesión personal, pero tiene un coste y no está comprobado. Es la salida si Telegram limita la cuenta.
- **Reenviar desde un chat**: es una sola petición, pero exige publicar antes en otro sitio y dar permiso de lectura.
- **La sesión dentro de la API**: el proceso expuesto a internet tendría la cuenta del dueño.
- **Repetir una vez lo que no se ve en el canal**: se construyó y se quitó. Tres revisiones seguidas encontraron formas de publicar dos veces o de perder
  un envío sin aviso.

## Consecuencias

- **Coste de no repetir**: en un corte raro, un chollo puede no salir en Telegram, pero siempre con aviso.
- Un contenedor más, con 192 MB como máximo, y una sesión que Telegram puede cerrar: entonces avisa una vez y sigue el bot.
- Quien administre el NAS controla la cuenta. Telegram puede limitar cuentas automatizadas; el ritmo es bajo, sin garantía.
- Publicar en el canal principal un chollo que salió hace menos de 10 minutos pide confirmación.
- **El resumen del domingo sale por la misma vía** (2026-12-30): una clave por semana (`w-<domingo>`) impide repetirlo. Solo se reintenta lo
  que es seguro que no salió (un rechazo, o una duda que el mensajero cierra como `no_salio`), hasta 3 veces. Tampoco repite WhatsApp, salvo el
  [caso límite conocido](../project/11-current-state.md) de una caída antes de registrarlo. A mano solo
  se admite en domingo: otro día llevaría otra clave y esa semana saldría dos veces. Sus rechazos (`source = panel`) no gastan los intentos de la noche.
- **Las manuales salen directas al canal principal** (2026-12-23): el paso por Admin y el reenvío a mano solo servían para los iconos. Admin queda para
  revisar algo antes.
