import * as React from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Lock, Plus, Upload } from 'lucide-react'
import { api } from '../../api/client'
import type { Page } from '../../api/types'
import { useAuthStore } from '../../store/auth'
import { PageHeader } from '../../components/layout/AppShell'
import { DataTable, type ColumnDef } from '../../components/common/DataTable'
import { Button } from '../../components/ui/Button'
import { Input } from '../../components/ui/Input'
import { Select } from '../../components/ui/Select'
import { StatusBadge } from '../../components/ui/Badge'
import { PersonDrawer } from './PersonDrawer'

interface PersonSummary {
  id: string
  person_code: string
  full_name: string
  aliases: string[]
  status: string
  identifiers: { id: string; kind: string; raw_value: string }[]
  masked: boolean
  updated_at: string | null
}

const STATUS_OPTIONS = [
  { value: 'recorded', label: 'Recorded' },
  { value: 'suspect', label: 'Suspect' },
  { value: 'accused', label: 'Accused' },
  { value: 'convicted', label: 'Convicted' },
]

export function PeopleListPage() {
  const navigate = useNavigate()
  const { hasPermission } = useAuthStore()
  const [page, setPage] = React.useState(1)
  const [pageSize, setPageSize] = React.useState(25)
  const [q, setQ] = React.useState('')
  const [debouncedQ, setDebouncedQ] = React.useState('')
  const [statusFilter, setStatusFilter] = React.useState('')
  const [drawerOpen, setDrawerOpen] = React.useState(false)

  React.useEffect(() => {
    const t = window.setTimeout(() => {
      setDebouncedQ(q)
      setPage(1)
    }, 300)
    return () => window.clearTimeout(t)
  }, [q])

  const { data, isLoading } = useQuery({
    queryKey: ['persons', page, pageSize, debouncedQ, statusFilter],
    queryFn: () => {
      const params = new URLSearchParams({ page: String(page), page_size: String(pageSize) })
      if (debouncedQ.trim()) params.set('q', debouncedQ.trim())
      if (statusFilter) params.set('status', statusFilter)
      return api.get<Page<PersonSummary>>(`/persons?${params.toString()}`)
    },
  })

  const columns: ColumnDef<PersonSummary>[] = [
    {
      key: 'person_code',
      header: 'Code',
      render: (r) => <span className="font-mono text-xs">{r.person_code}</span>,
    },
    {
      key: 'full_name',
      header: 'Name',
      render: (r) => (
        <div className="flex items-center gap-1.5">
          <span className="font-medium text-text">{r.full_name}</span>
          {r.masked && (
            <span title="Restricted: not in your scope">
              <Lock className="h-3.5 w-3.5 text-text-3" aria-hidden="true" />
            </span>
          )}
        </div>
      ),
    },
    {
      key: 'aliases',
      header: 'Aliases',
      render: (r) =>
        r.aliases.length > 0 ? (
          <span className="text-text-2">{r.aliases.slice(0, 2).join(', ')}</span>
        ) : (
          '—'
        ),
    },
    {
      key: 'status',
      header: 'Status',
      render: (r) => <StatusBadge status={r.status} />,
    },
    {
      key: 'identifiers',
      header: 'Identifiers',
      render: (r) => <span className="tabular-nums">{r.identifiers.length}</span>,
    },
  ]

  return (
    <div>
      <PageHeader
        breadcrumb="Registry"
        title="People"
        subtitle={`${data?.total ?? 0} people in the registry`}
        actions={
          <div className="flex items-center gap-2">
            {(hasPermission('registry.import') || hasPermission('admin.import')) && (
              <Link to="/import">
                <Button variant="secondary">
                  <Upload className="h-4 w-4" aria-hidden="true" />
                  <span>Import</span>
                </Button>
              </Link>
            )}
            {hasPermission('registry.write') && (
              <Button onClick={() => setDrawerOpen(true)}>
                <Plus className="h-4 w-4" aria-hidden="true" />
                <span>Add person</span>
              </Button>
            )}
          </div>
        }
      />

      <div className="mb-4 flex flex-wrap items-end gap-3">
        <div className="w-72">
          <Input
            placeholder="Search name, code, phone, vehicle…"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
        </div>
        <div className="w-44">
          <Select
            placeholder="All statuses"
            options={STATUS_OPTIONS}
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value)
              setPage(1)
            }}
          />
        </div>
      </div>

      <DataTable
        columns={columns}
        rows={data?.items ?? []}
        rowKey={(r) => r.id}
        loading={isLoading}
        total={data?.total}
        page={page}
        pageSize={pageSize}
        onPageChange={setPage}
        onPageSizeChange={(s) => {
          setPageSize(s)
          setPage(1)
        }}
        onRowClick={(r) => navigate(`/registry/${r.person_code}`)}
        emptyTitle="The registry is empty"
        emptyDescription="People appear here when records are imported or added from a case."
      />

      <PersonDrawer open={drawerOpen} onClose={() => setDrawerOpen(false)} />
    </div>
  )
}
