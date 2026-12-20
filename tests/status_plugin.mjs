// Exercise the shipped ESM entry with an in-memory SDK and minimal hook harness.
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { SourceTextModule, SyntheticModule, createContext } from 'node:vm'

let now = 0, tick, page, gateway = {}, response, calls = 0
const host = {
  state: { gatewayProfile: 'orchid', gateway: 'open', connectionId: 'local' },
  getGateway: () => gateway,
  request: async (method, args, timeout) => {
    calls++
    assert.equal(method, 'plugin.secure-memory-status.status')
    assert.equal(JSON.stringify(args), '{}')
    assert.equal(timeout, 5000)
    return response
  }
}
let slots, index, effect, cleanup
const react = {
  createElement: (type, props, ...children) => ({ type, props, children }),
  useState(initial) {
    const n = index++
    if (!(n in slots)) slots[n] = initial
    return [slots[n], v => { slots[n] = typeof v === 'function' ? v(slots[n]) : v }]
  },
  useEffect(fn) { effect = fn }
}
const context = createContext({
  Date: { now: () => now },
  setTimeout(fn) { tick = fn; return 1 },
  clearTimeout() { tick = undefined }
})
const sdk = { host, useValue: v => v }
const source = await readFile(new URL('../integrations/secure-memory-status/desktop/plugin.js', import.meta.url), 'utf8')
const module = new SourceTextModule(source, { context })
await module.link(name => {
  const values = name === 'react' ? react : name === '@hermes/plugin-sdk' ? sdk : null
  assert.ok(values)
  return new SyntheticModule(Object.keys(values), function () {
    for (const [k,v] of Object.entries(values)) this.setExport(k,v)
  }, { context })
})
await module.evaluate()
const plugin = module.namespace.default
assert.equal(plugin.id, 'secure-memory-status')
assert.equal(plugin.name, 'Secure memory by skillsharer')
assert.equal(plugin.defaultEnabled, false)
plugin.register({ registerSettingsPage: p => { page = p } })
const route = () => page.render().type()
function render() {
  index = 0
  const view = route()
  return JSON.stringify(view.type(view.props))
}
async function mount() {
  cleanup?.()
  slots = []
  render()
  cleanup = effect()
  await new Promise(resolve => setImmediate(resolve))
  return render()
}

const grant = { state:'ready', actions:['read','search'], remaining_seconds:2, token:'private-canary' }
response = grant
const visible = await mount()
assert.match(visible, /Read records/)
assert.doesNotMatch(visible, /private-canary/)
now += 2001
tick()
assert.match(render(), /expired/)
assert.equal(calls, 1)
response = { ...grant, actions:['search', 'unexpected'] }
assert.match(await mount(), /No verified access/)
let finish
response = new Promise(resolve => { finish = resolve })
const first = route().props.key
await mount()
host.state.gatewayProfile = 'iris'
assert.notEqual(first, route().props.key)
response = { state:'unavailable' }
await mount()
finish(grant)
await new Promise(resolve => setImmediate(resolve))
assert.doesNotMatch(render(), /Read records/)
host.state.gateway = 'idle'
const before = calls
assert.match(await mount(), /Connect to the task gateway/)
assert.equal(calls, before)
console.log('Standalone status panel contract passed')
