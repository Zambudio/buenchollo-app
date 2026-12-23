// Baileys 7.0.0-rc14 no atiende los nodos `<status>` (historias de contactos):
// WhatsApp se queda sin su acuse y cierra la conexión a los 50 minutos, una y
// otra vez (WhiskeySockets/Baileys#2858). Aquí solo se acusa el recibo; el
// estado no se lee ni se guarda. Quitar al subir a Baileys >= 7.0.1, que ya lo
// hace, para no acusar dos veces.
export function ackStatuses(sock, onError = () => {}) {
  sock.ws.on('CB:status', (node) => {
    sock.sendMessageAck(node).catch(onError)
  })
}
