import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'

const sdk = vi.hoisted(() => {
  const gateway = {}
  return {
    host: {
      getGateway: () => gateway,
      request: vi.fn(),
      state: { gateway: 'open', gatewayProfile: 'orchid', connectionId: 'local' }
    },
    useValue: (value: string) => value
  }
})
vi.mock('@hermes/plugin-sdk', () => sdk)
const plugin = (await import('./secure-status-plugin.js')).default

afterEach(() => {
  cleanup()
  vi.resetAllMocks()
  sdk.host.state.gatewayProfile = 'orchid'
})

function page() {
  const registerSettingsPage = vi.fn()
  plugin.register({ registerSettingsPage })
  return registerSettingsPage.mock.calls[0][0]
}

it('shows only allowlisted actions and clears access on refresh', async () => {
  sdk.host.request.mockResolvedValueOnce({ state: 'ready', actions: ['read'], remaining_seconds: 60, token: 'hidden' })
  render(page().render())
  await screen.findByText('Read records')
  expect(screen.queryByText('hidden')).toBeNull()
  sdk.host.request.mockResolvedValueOnce({ state: 'unavailable' })
  fireEvent.click(screen.getByText('Refresh access'))
  await screen.findByText(/No verified access/)
  expect(screen.queryByText('Read records')).toBeNull()
})

it('ignores a late response from a previous gateway profile', async () => {
  let finish!: (data: unknown) => void
  sdk.host.request.mockReturnValueOnce(new Promise(resolve => { finish = resolve }))
  const view = render(page().render())
  sdk.host.state.gatewayProfile = 'iris'
  sdk.host.request.mockResolvedValueOnce({ state: 'unavailable' })
  view.rerender(page().render())
  await screen.findByText(/No verified access/)
  await act(async () => { finish({ state: 'ready', actions: ['read'], remaining_seconds: 60 }) })
  expect(screen.queryByText('Read records')).toBeNull()
})

it('guides setup without collecting credentials and verifies the current gateway', async () => {
  sdk.host.request.mockResolvedValueOnce({ state: 'wrong_provider' })
  render(page().render())
  await screen.findByText(/Select secure_memory as the memory provider/)
  for (let i = 0; i < 3; i++) fireEvent.click(screen.getByText('Next'))
  expect(screen.queryByRole('textbox')).toBeNull()
  sdk.host.request.mockResolvedValueOnce({ state: 'locked' })
  fireEvent.click(screen.getByText('Verify now'))
  await screen.findByText(/Locked/)
})
