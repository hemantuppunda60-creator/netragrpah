import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { SummaryTab } from '../features/cases/SummaryTab'
import { TrendsPage } from '../features/trends/TrendsPage'
import { AssistantPage } from '../features/assistant/AssistantPage'
import { useAuthStore } from '../store/auth'

vi.mock('../api/client', () => ({
  api: {
    get: vi.fn().mockImplementation((url: string) => {
      if (url.includes('/reports')) return Promise.resolve({ items: [] })
      if (url.includes('/analytics/trends')) {
        return Promise.resolve({
          series: [],
          by_category: [],
          by_branch: [],
          by_status: [],
          day_hour_grid: Array.from({ length: 7 }, () => Array(24).fill(0)),
          forecast: { enough_history: false, expected_next_month: null, next_period: null },
        })
      }
      if (url.includes('/analytics/hotspots')) {
        return Promise.resolve({ cells: [], top_areas: [], points: [], unlocated: 0, grid_km: 5 })
      }
      if (url.includes('/chat/sessions')) return Promise.resolve({ items: [] })
      if (url.includes('/chat/suggestions')) return Promise.resolve({ items: ['How many cases are open?'] })
      return Promise.resolve({ items: [] })
    }),
    post: vi.fn().mockResolvedValue({
      generated_with: 'template',
      generated_at: new Date().toISOString(),
      case_updated_at: null,
      sections: [{ title: 'Case at a glance', items: [{ text: 'Demo summary fact.', citations: [] }] }],
      disclaimer: 'Not evidence.',
    }),
    delete: vi.fn().mockResolvedValue({}),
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

describe('M-8 Summary, Trends & Assistant screens', () => {
  beforeEach(() => {
    useAuthStore.setState({
      permissions: ['summary.generate', 'report.export', 'trends.view', 'hotspots.view', 'chat.use'],
      settings: {},
    })
  })

  it('renders SummaryTab with template badge and Export PDF', async () => {
    wrap(<SummaryTab caseId="c-1" />)
    expect(await screen.findByText(/generated from rules/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /export pdf/i })).toBeInTheDocument()
  })

  it('renders TrendsPage empty state', async () => {
    wrap(<TrendsPage />)
    expect(await screen.findByRole('heading', { name: /trends & hotspots/i })).toBeInTheDocument()
    expect(await screen.findByText(/not enough data yet/i)).toBeInTheDocument()
  })

  it('renders AssistantPage with suggestion chips and scope footer', async () => {
    wrap(<AssistantPage />)
    expect(await screen.findByText(/based on your accessible cases only/i)).toBeInTheDocument()
    expect(await screen.findByRole('button', { name: /how many cases are open\?/i })).toBeInTheDocument()
  })
})
