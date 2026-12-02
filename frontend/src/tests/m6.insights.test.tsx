import { describe, it, expect, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import '../lib/i18n'
import { useAuthStore } from '../store/auth'
import { InsightsTab } from '../features/cases/InsightsTab'

function wrap(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('M-6 Insights Tab', () => {
  beforeEach(() => {
    useAuthStore.setState({
      token: 'test-token',
      user: {
        id: 'u1',
        officer_id: 'an01',
        full_name: 'Crime Analyst',
        role: 'crime_analyst',
        branch: null,
        must_change_password: false,
        preferences: {},
      },
      permissions: ['case.read', 'analysis.view_advanced', 'prediction.review', 'flags.review'],
      settings: { org_name: 'Test Org' },
      initialized: true,
      needsSetup: false,
    })
  })

  it('renders InsightsTab cards with attention, communities, predictions, and patterns headings', () => {
    wrap(<InsightsTab caseId="c-1" />)
    expect(screen.getByRole('heading', { name: /entities for review \(attention score\)/i })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: /communities/i })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: /predicted links/i })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: /patterns/i })).toBeInTheDocument()
  })
})
