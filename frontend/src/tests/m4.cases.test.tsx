import { describe, it, expect, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import '../lib/i18n'
import { useAuthStore } from '../store/auth'
import { CasesListPage } from '../features/cases/CasesListPage'
import { CreateCasePage } from '../features/cases/CreateCasePage'
import { CaseWorkspacePage } from '../features/cases/CaseWorkspacePage'

function wrap(ui: React.ReactElement, initialPath = '/') {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[initialPath]}>{ui}</MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('M-4 Cases & Evidence screens', () => {
  beforeEach(() => {
    useAuthStore.setState({
      token: 'test-token',
      user: {
        id: 'u1',
        officer_id: 'inv01',
        full_name: 'Investigator One',
        role: 'station_operator',
        branch: null,
        must_change_password: false,
        preferences: {},
      },
      permissions: ['case.read', 'case.create', 'case.write', 'evidence.read', 'evidence.upload'],
      settings: { org_name: 'Test Org' },
      initialized: true,
      needsSetup: false,
    })
  })

  it('renders CasesListPage with New case button and search', () => {
    wrap(<CasesListPage />)
    expect(screen.getByText('Cases')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /new case/i })).toBeInTheDocument()
    expect(screen.getByPlaceholderText(/search title, case code/i)).toBeInTheDocument()
  })

  it('renders CreateCasePage form fields', () => {
    wrap(<CreateCasePage />)
    expect(screen.getByText('New case')).toBeInTheDocument()
    expect(screen.getByLabelText(/title \*/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /create case/i })).toBeInTheDocument()
  })

  it('renders CaseWorkspacePage route shell', () => {
    wrap(
      <Routes>
        <Route path="/cases/:caseCode" element={<CaseWorkspacePage />} />
      </Routes>,
      '/cases/NGPS%2F2026%2F0001',
    )
    expect(screen.getByText(/loading case/i)).toBeInTheDocument()
  })
})
