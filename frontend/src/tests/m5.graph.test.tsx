import { describe, it, expect, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import '../lib/i18n'
import { useAuthStore } from '../store/auth'
import { GraphTab } from '../features/cases/GraphTab'

function wrap(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('M-5 Graph Tab', () => {
  beforeEach(() => {
    useAuthStore.setState({
      token: 'test-token',
      user: {
        id: 'u1',
        officer_id: 'inv01',
        full_name: 'Investigator One',
        role: 'investigating_officer',
        branch: null,
        must_change_password: false,
        preferences: {},
      },
      permissions: ['case.read', 'graph.view', 'analysis.run'],
      settings: { org_name: 'Test Org' },
      initialized: true,
      needsSetup: false,
    })
  })

  it('renders GraphTab toolbar, search, and list fallback toggle', () => {
    wrap(<GraphTab caseId="c-1" />)
    expect(screen.getByLabelText(/search graph nodes/i)).toBeInTheDocument()
    expect(screen.getByLabelText(/colour by/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /list/i })).toBeInTheDocument()
  })
})
