import { describe, it, expect, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import '../lib/i18n'
import { useAuthStore } from '../store/auth'
import { PeopleListPage } from '../features/registry/PeopleListPage'
import { DuplicatesPage } from '../features/registry/DuplicatesPage'
import { ImportWizardPage } from '../features/imports/ImportWizardPage'

function wrap(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('M-3 Registry & Import Wizard screens', () => {
  beforeEach(() => {
    useAuthStore.setState({
      token: 'test-token',
      user: {
        id: 'u1',
        officer_id: 'op01',
        full_name: 'Station Operator',
        role: 'station_operator',
        branch: null,
        must_change_password: false,
        preferences: {},
      },
      permissions: ['registry.read', 'registry.write', 'registry.import', 'duplicates.review'],
      settings: { org_name: 'Test Org' },
      initialized: true,
      needsSetup: false,
    })
  })

  it('renders PeopleListPage with Add person and Import buttons', () => {
    wrap(<PeopleListPage />)
    expect(screen.getByText('People')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /add person/i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /import/i })).toBeInTheDocument()
  })

  it('renders DuplicatesPage empty state', () => {
    wrap(<DuplicatesPage />)
    expect(screen.getByText('Duplicate review')).toBeInTheDocument()
    expect(screen.getByText('No possible duplicates')).toBeInTheDocument()
  })

  it('renders ImportWizardPage step 1', () => {
    wrap(<ImportWizardPage />)
    expect(screen.getByText('Import wizard')).toBeInTheDocument()
    expect(screen.getByText('1. Choose type and file')).toBeInTheDocument()
  })
})
