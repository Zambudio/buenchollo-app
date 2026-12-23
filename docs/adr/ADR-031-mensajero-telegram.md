# ADR-031: Publicar en el canal principal con la cuenta del dueño

**Fecha**: 2026-12-23 · **Estado**: aceptado, sin instalar

## Contexto

Un bot no puede poner iconos animados en un **canal**, salvo que compre un nombre adicional en Fragment. La cuenta Premium del dueño sí: la prueba real
del 2026-12-23 conservó iconos, formato y enlaces, sin remitente. El dueño quiere lo mismo en todo lo que sale en el canal principal, también lo automático.

## Decisión

- Un servicio aparte, `buenchollo-mensajero`, tiene la sesión y **solo sabe publicar en el canal principal**. La API le pasa el post ya hecho.
- **Escribe el post; no lo reenvía desde Admin.** Así no necesita leer ese chat ni publicar antes en otro sitio, y es una sola operación.
- **El bot es el respaldo**, y solo publica si es seguro que el mensajero no lo ha hecho ni lo hará.
- **Una duda la resuelve el mensajero** releyendo los últimos mensajes del canal principal, solo ese canal y solo para eso. Si está, se confirma; si
  falta, se publica **una** vez más con el mismo `random_id`, que Telegram no acepta dos veces. Si no se puede saber, no se repite.
- **Nada queda en silencio**: lo que no salió o no se sabe se marca en el panel (`telegram_doubts`) y sale en un solo aviso privado. Vale para lo
  manual, lo programado y lo automático, lo envíe quien lo envíe.
- Encargos en `telegram_relays`, con índice único por canal y chollo mientras están en curso, y un registro propio en el servicio.
- La sesión vive en un volumen de Docker propio. La imagen y el compose llegan desde git por SSH, no desde la carpeta compartida.
- Interruptor `TELEGRAM_RELAY_ENABLED`, apagado por defecto. Parar el contenedor equivale a apagarlo.

## Alternativas

- **Nombre de Fragment para el bot**: sin sesión personal, pero tiene un coste y no está comprobado. Es la salida si Telegram limita la cuenta.
- **Reenviar desde un chat**: es una sola petición, pero exige publicar antes en otro sitio y dar permiso de lectura.
- **La sesión dentro de la API**: el proceso expuesto a internet tendría la cuenta del dueño.

## Consecuencias

- Un contenedor más, con 192 MB como máximo, y una sesión que Telegram puede cerrar: entonces avisa una vez y sigue el bot.
- Quien administre el NAS controla la cuenta. Telegram puede limitar cuentas automatizadas; el ritmo es bajo, sin garantía.
- Publicar en el canal principal un chollo que salió hace menos de 10 minutos pide confirmación.
