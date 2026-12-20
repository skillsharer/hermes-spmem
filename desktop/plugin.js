import { host, useValue } from '@hermes/plugin-sdk'
import { createElement as h, useEffect, useState } from 'react'

const labels = new Map([
  ['read', 'Read records'],
  ['search', 'Search memory'],
  ['propose', 'Propose changes for owner review'],
  ['use_credential', 'Run one approved credential check']
])

function snapshot(data, started) {
  const ttl = data?.remaining_seconds
  const actions = data?.actions
  if (data?.state !== 'ready' || !Number.isInteger(ttl) || ttl < 1 || ttl > 3600 ||
      !Array.isArray(actions) || !actions.length || !actions.every(a => labels.has(a))) return null
  return { actions: [...new Set(actions)], expires: started + ttl * 1000 }
}

function Permissions({ profile, connected }) {
  const [attempt, refresh] = useState(0)
  const [result, setResult] = useState({ state: 'checking' })

  useEffect(() => {
    const gateway = host.getGateway()
    if (!connected || !gateway) {
      setResult({ state: 'offline' })
      return
    }
    let disposed = false
    let timer
    const started = Date.now()
    const current = () => !disposed && gateway === host.getGateway()
    async function check() {
      try {
        const response = await host.request('plugin.secure-memory-status.status', {}, 5000)
        if (disposed) return
        if (!current()) {
          setResult({ state: "unavailable" })
          return
        }
        const grant = snapshot(response, started)
        if (!grant) {
          setResult({ state: 'unavailable' })
          return
        }
        function tick() {
          if (disposed) return
          if (!current()) {
            setResult({ state: 'unavailable' })
            return
          }
          const remaining = Math.ceil((grant.expires - Date.now()) / 1000)
          if (remaining <= 0) {
            setResult({ state: 'expired' })
            return
          }
          setResult({ state: 'ready', actions: grant.actions, remaining })
          timer = setTimeout(tick, 1000)
        }
        tick()
      } catch {
        if (!disposed) setResult({ state: 'unavailable' })
      }
    }
    check()
    return () => {
      disposed = true
      clearTimeout(timer)
    }
  }, [attempt, connected])

  const messages = {
    checking: 'Checking task permissions…',
    offline: 'Connect to the task gateway to check permissions.',
    unavailable: 'No verified access. Check the plugin, status setting and task lease.',
    expired: 'The last permission snapshot expired. Refresh to check for a new grant.'
  }
  return h('section', { style: { maxWidth: '42rem', padding: '16px', lineHeight: 1.6 } },
    h('h2', { style: { fontWeight: 600, fontSize: '1.15rem' } }, 'Secure memory'),
    h('p', null, 'Active gateway profile · ', profile || 'Default'),
    h('div', { style: { margin: '16px 0', padding: '16px', border: '1px solid currentColor', borderRadius: '12px' } },
      result.state === 'ready'
        ? h('div', null,
            h('strong', null, 'Access at last check'),
            h('ul', { style: { paddingLeft: '20px', listStyle: 'disc' } },
              result.actions.map(a => h('li', { key: a }, labels.get(a)))),
            h('p', null, 'Estimated time left · ', result.remaining, ' s'),
            h('small', null, 'Permissions may be revoked earlier. Refresh to verify.'))
        : h('p', { role: 'status' }, messages[result.state]),
      h('button', { type: 'button', disabled: !connected || result.state === 'checking',
        style: { marginTop: '12px', border: '1px solid currentColor', borderRadius: '8px', padding: '5px 12px' },
        onClick: () => { setResult({ state: 'checking' }); refresh(n => n + 1) }
      }, 'Refresh access')),
    h('details', null,
      h('summary', null, 'Manage encrypted records'),
      h('p', null, 'Open local-memory-owner in the trusted owner account. Never enter your vault passphrase in chat.')))
}

function Page() {
  const connection = useValue(host.state.connectionId)
  const profile = useValue(host.state.gatewayProfile)
  const state = useValue(host.state.gateway)
  return h(Permissions, { key: JSON.stringify([connection, profile, state]), profile, connected: state === 'open' })
}

export default {
  id: 'secure-memory-status',
  name: 'Secure memory by skillsharer',
  description: 'By skillsharer. Read-only permissions for the active gateway profile.',
  defaultEnabled: false,
  register(ctx) {
    ctx.registerSettingsPage({ id: 'access', title: 'Secure memory', render: () => h(Page) })
  }
}
