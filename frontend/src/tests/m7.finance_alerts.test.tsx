import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { FinanceTab } from '../features/cases/FinanceTab'
import { TimelineTab } from '../features/cases/TimelineTab'
import { AccessTab } from '../features/cases/AccessTab'
import { AlertsPage } from '../features/alerts/AlertsPage'
import { AccessRequestsPage } from '../features/alerts/AccessRequestsPage'
import { useAuthStore } from '../store/auth'

vi.mock('../api/client', () => ({
  api: {
    get: vi.fn().mockImplementation((url: string) => {
      if (url.includes('/finance/summary')) {
        return Promise.resolve({
          total_volume: 142500,
          txn_count: 3,
          account_count: 4,
          flagged_count: 3,
          by_kind: { structuring: 1 },
          by_channel: [],
          monthly: [],
          rules_in_use: { structuring_threshold: 50000 },
        })
      }
      if (url.includes('/finance/transactions')) {
        return Promise.resolve({ items: [], total: 0 })
      }
      if (url.includes('/finance/trail')) {
        return Promise.resolve({ nodes: [], edges: [], truncated: false, total_flows: 0 })
      }
      if (url.includes('/graph/timeline')) {
        return Promise.resolve({ min: null, max: null, bucket: 'day', buckets: [], events: [] })
      }
      if (url.includes('/alerts')) {
        return Promise.resolve({ items: [], total: 0 })
      }
      if (url.includes('/access-requests')) {
        return Promise.resolve({ items: [] })
      }
      return Promise.resolve([])
    }),
    post: vi.fn().mockResolvedValue({}),
  },
}))

function wrap(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>
  )
}

describe('M-7 Finance, Timeline, Alerts & Access screens', () => {
  beforeEach(() => {
    useAuthStore.setState({
      permissions: ['finance.view', 'alerts.view', 'access.request', 'access.approve'],
    })
  })

  it('renders FinanceTab with empty/loaded state', async () => {
    wrap(<FinanceTab caseId="c-1" />)
    expect(await screen.findByText(/money flow diagram/i)).toBeInTheDocument()
    expect(screen.getByText(/detected patterns/i)).toBeInTheDocument()
  })

  it('renders TimelineTab empty state', async () => {
    wrap(<TimelineTab caseId="c-1" />)
    expect(await screen.findByText(/no dated events yet/i)).toBeInTheDocument()
  })

  it('renders AlertsPage and AccessRequestsPage and AccessTab', async () => {
    wrap(<AlertsPage />)
    expect(await screen.findByRole('heading', { name: /cross-branch alerts/i })).toBeInTheDocument()

    wrap(<AccessRequestsPage />)
    expect(await screen.findByRole('heading', { name: /access requests/i })).toBeInTheDocument()

    wrap(<AccessTab caseId="c-1" sharingLevel="branch" canEdit />)
    expect(await screen.findByRole('heading', { name: /case sharing level/i })).toBeInTheDocument()
  })
})
