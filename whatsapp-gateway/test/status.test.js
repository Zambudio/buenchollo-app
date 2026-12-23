import assert from 'node:assert/strict'
import { EventEmitter } from 'node:events'
import { test } from 'node:test'

import { ackStatuses } from '../src/status.js'

const NODE = { tag: 'status', attrs: { id: 'ABC', from: 'status@broadcast', type: 'media' } }
const tick = () => new Promise((resolve) => setImmediate(resolve))

test('acusa cada estado una vez y sin código de error', async () => {
  const calls = []
  const sock = { ws: new EventEmitter(), sendMessageAck: async (...args) => { calls.push(args) } }
  ackStatuses(sock)

  sock.ws.emit('CB:status', NODE)
  await tick()

  assert.deepEqual(calls, [[NODE]])
})

test('un acuse que falla se notifica y no tumba el proceso', async () => {
  const errors = []
  const sock = { ws: new EventEmitter(), sendMessageAck: async () => { throw new Error('Connection Closed') } }
  ackStatuses(sock, (err) => errors.push(err.message))

  sock.ws.emit('CB:status', NODE)
  await tick()

  assert.deepEqual(errors, ['Connection Closed'])
})
