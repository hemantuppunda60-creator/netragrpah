import { describe, it, expect, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import '../lib/i18n'
import { useAuthStore } from '../store/auth'
import { DashboardPage } from '../features/dashboard/DashboardPage'
import { PermissionsPage } from '../features/admin/PermissionsPage'
import { AuditLogPage } from '../features/admin/AuditLogPage'

function wrap(ui: React.ReactElement) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('M-2 Dashboard & Admin screens', () => {
  beforeEach(() => {
    useAuthStore.setState({
      token: 'test-token',
      user: {
        id: 'u1',
        officer_id: 'admin01',
        full_name: 'Admin User',
        role: 'administrator',
        branch: null,
        must_change_password: false,
        preferences: {},
      },
      permissions: ['admin.dashboards', 'admin.permissions', 'audit.view'],
      settings: { org_name: 'Test Org' },
      initialized: true,
      needsSetup: false,
    })
  })

  it('renders DashboardPage greeting and Customise button for admin', () => {
    wrap(<DashboardPage />)
    expect(screen.getByRole('heading', { name: /Admin/i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /customise/i })).toBeInTheDocument()
  })

  it('renders PermissionsPage header and Save changes button', () => {
    wrap(<PermissionsPage />)
    expect(screen.getByText('Permissions')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /save changes/i })).toBeInTheDocument()
  })

  it('renders AuditLogPage header and Verify integrity button', () => {
    wrap(<AuditLogPage />)
    expect(screen.getByText('Audit log')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /verify integrity/i })).toBeInTheDocument()
  })
})
