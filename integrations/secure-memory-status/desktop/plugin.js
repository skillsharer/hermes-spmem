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
  const [step, select] = useState(0)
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
        if (['wrong_provider', 'missing_provider', 'partial', 'locked'].includes(response?.state)) {
          setResult({ state: response.state })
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
    wrong_provider: 'Unprotected · Select secure_memory as the memory provider. secure-memory-status is only the plugin ID.',
    missing_provider: 'Unprotected · Install the Python provider in the gateway environment.',
    locked: 'Locked · Grant access in the owner app and launch the selected profile again.',
    partial: 'Partially protected · The vault answered, but native memory or session settings are unsafe.',
    offline: 'Connect to the task gateway to check permissions.',
    unavailable: 'No verified access. Native memory may still be active. Check the gateway plugin, status sharing and lease.',
    expired: 'The last permission snapshot expired. Refresh to check for a new grant.'
  }
  const steps = [
    ['Choose the task profile', 'Open local-memory-setup as the restricted Hermes user. Choose Set up Hermes, install the provider in the gateway Python environment and select the profile’s config.yaml. Write down the task UID or SID.'],
    ['Connect a vault', 'Switch to a separate owner account. In Manage vault, create or unlock a vault and grant this task account read and search for one namespace. For optional imports stop the service, choose Edit offline, then import and review MEMORY.md or USER.md.'],
    ['Apply the policy', 'Quit Desktop. In task setup enter the owner ID, endpoint and five-minute lease privately. Choose Apply to profile to disable native memory, profile injection, recall spill and session search. Existing files are retained.'],
    ['Verify the gateway', 'Re-enter the lease, enable status sharing only for trusted clients and choose Launch Desktop. Refresh here. Start a new chat and verify a synthetic fact with secure_memory_search. Do not rely on an old conversation.']
  ]
  const button = { marginRight: '8px', marginTop: '10px', padding: '6px 12px', border: '1px solid currentColor', borderRadius: '8px' }
  return h('section', { style: { maxWidth: '42rem', padding: '16px', lineHeight: 1.6 } },
    h('h2', { style: { fontWeight: 600, fontSize: '1.15rem' } }, 'Secure memory'),
    h('p', null, 'Active gateway profile · ', profile || 'Default'),
    h('div', { style: { margin: '16px 0', padding: '16px', border: '1px solid currentColor', borderRadius: '12px' } },
      result.state === 'ready'
        ? h('div', null,
            h('strong', null, 'Protected memory settings · Access at last check'),
            h('ul', { style: { paddingLeft: '20px', listStyle: 'disc' } },
              result.actions.map(a => h('li', { key: a }, labels.get(a)))),
            h('p', null, 'Estimated time left · ', result.remaining, ' s'),
            h('small', null, 'Permissions may be revoked earlier. Refresh to verify.'))
        : h('p', { role: 'status' }, messages[result.state]),
      h('button', { type: 'button', disabled: !connected || result.state === 'checking',
        style: { marginTop: '12px', border: '1px solid currentColor', borderRadius: '8px', padding: '5px 12px' },
        onClick: () => { setResult({ state: 'checking' }); refresh(n => n + 1) }
      }, 'Refresh access')),
    h('small', null, 'Checks the gateway profile only. Existing files, chat history and model traffic are outside this check.'),
    h('h3', { style: { marginTop: '18px', fontWeight: 600 } }, 'Setup · ', step + 1, ' of 4 · ', steps[step][0]),
    h('p', null, steps[step][1]),
    h('button', { type: 'button', style: button, disabled: step === 0, onClick: () => select(step - 1) }, 'Back'),
    h('button', { type: 'button', style: button, onClick: () => {
      if (step < 3) select(step + 1)
      else { setResult({ state: 'checking' }); refresh(n => n + 1) }
    }, disabled: step === 3 && !connected }, step < 3 ? 'Next' : 'Verify now'),
    h('p', { style: { marginTop: '12px' } }, 'Never enter passwords or leases in chat. ',
      h('a', { href: 'https://github.com/skillsharer/hermes-spmem/blob/main/docs/SETUP.md',
        target: '_blank', rel: 'noopener noreferrer' }, 'Setup instructions')))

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
