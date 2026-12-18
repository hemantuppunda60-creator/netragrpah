import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { TasksTab } from '../features/cases/TasksTab'
import { useAuthStore } from '../store/auth'

vi.mock('../api/client', () => ({
  HttpError: class extends Error {},
  api: {
    get: vi.fn().mockResolvedValue({
      items: [
        {
          id: 't1',
          case_id: 'c1',
          case_code: 'NGPS/2026/0008',
          title: 'Check call records',
          description: 'Review CDRs',
          assigned_to: 'u-analyst',
          assigned_to_name: 'Demo Crime Analyst',
          assigned_to_officer_id: 'DEMO_ANALYST',
          created_by: 'u-io',
          created_by_name: 'Demo Investigating Officer',
          priority: 'high',
          status: 'To Do',
          due_date: '2026-12-20',
          is_overdue: false,
          approved_by: null,
          approved_by_name: null,
          completed_at: null,
          created_at: null,
        },
      ],
      assignable_users: [
        {
          id: 'u-analyst',
          officer_id: 'DEMO_ANALYST',
          full_name: 'Demo Crime Analyst',
          role: 'crime_analyst',
          has_case_access: true,
        },
      ],
    }),
    post: vi.fn(),
    patch: vi.fn(),
  },
}))

describe('Case TasksTab', () => {
  it('renders task assignment form for task.create and status actions', async () => {
    useAuthStore.setState({
      user: {
        id: 'u-io',
        officer_id: 'DEMO_IO',
        full_name: 'Demo Investigating Officer',
        role: 'investigating_officer',
        branch: null,
        must_change_password: false,
        preferences: {},
      },
      permissions: ['case.read', 'task.create', 'task.update', 'task.approve'],
      initialized: true,
    })

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <TasksTab caseId="c1" />
        </MemoryRouter>
      </QueryClientProvider>,
    )

    expect(await screen.findByText('Assign new task')).toBeInTheDocument()
    expect(await screen.findByText('Check call records')).toBeInTheDocument()
    expect(screen.getByText('To Do')).toBeInTheDocument()
    expect(screen.getByText('Start (In Progress)')).toBeInTheDocument()
  })
})
