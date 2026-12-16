import * as React from 'react'
import { useQuery } from '@tanstack/react-query'
import { Download, ShieldCheck } from 'lucide-react'
import { api } from '../../api/client'
import type { Page } from '../../api/types'
import { PageHeader } from '../../components/layout/AppShell'
import { DataTable, type ColumnDef } from '../../components/common/DataTable'
import { Banner } from '../../components/common/Banner'
import { Button } from '../../components/ui/Button'
import { Input } from '../../components/ui/Input'
import { Select } from '../../components/ui/Select'
import { StatusBadge } from '../../components/ui/Badge'
import { Drawer } from '../../components/ui/Dialog'
import { useAuthStore } from '../../store/auth'

interface AuditRow {
  id: number
  ts: string
  officer_id: string | null
  role: string | null
  action: string
  object_type: string | null
  object_id: string | null
  outcome: string
  ip: string | null
  request_id: string | null
  details: Record<string, unknown>
}

interface VerifyResponse {
  ok: boolean
  checked: number
  first_broken_id?: number
}

export function AuditLogPage() {
  const token = useAuthStore((s) => s.token)
  const [page, setPage] = React.useState(1)
  const [pageSize, setPageSize] = React.useState(25)
  const [q, setQ] = React.useState('')
  const [outcome, setOutcome] = React.useState('')
  const [selected, setSelected] = React.useState<AuditRow | null>(null)
  const [verifyResult, setVerifyResult] = React.useState<VerifyResponse | null>(null)
  const [verifying, setVerifying] = React.useState(false)

  const { data, isLoading } = useQuery({
    queryKey: ['audit', page, pageSize, q, outcome],
    queryFn: () => {
      const params = new URLSearchParams({ page: String(page), page_size: String(pageSize) })
      if (q.trim()) params.set('q', q.trim())
      if (outcome) params.set('outcome', outcome)
      return api.get<Page<AuditRow>>(`/audit?${params.toString()}`)
    },
  })

  const handleVerify = async () => {
    setVerifying(true)
    try {
      const res = await api.get<VerifyResponse>('/audit/verify')
      setVerifyResult(res)
    } finally {
      setVerifying(false)
    }
  }

  const handleExport = async () => {
    const res = await fetch('/api/audit/export', {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
    if (!res.ok) return
    const blob = await res.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = 'audit_log.csv'
    a.click()
    URL.revokeObjectURL(url)
  }

  const columns: ColumnDef<AuditRow>[] = [
    {
      key: 'ts',
      header: 'Time',
      render: (r) => (
        <span className="font-mono text-2xs text-text-2">
          {new Date(r.ts).toLocaleString()}
        </span>
      ),
    },
    { key: 'officer_id', header: 'Actor', render: (r) => r.officer_id ?? 'system' },
    { key: 'action', header: 'Action', render: (r) => <span className="font-mono text-xs">{r.action}</span> },
    {
      key: 'object',
      header: 'Object',
      render: (r) => (r.object_type ? `${r.object_type}` : '—'),
    },
    {
      key: 'outcome',
      header: 'Result',
      render: (r) => (
        <StatusBadge
          status={r.outcome === 'allowed' ? 'done' : 'failed'}
          label={r.outcome}
        />
      ),
    },
    {
      key: 'reason',
      header: 'Reason / Details',
      render: (r) => {
        const d = r.details || {}
        const msg =
          (typeof d.reason === 'string' && d.reason) ||
          (typeof d.message === 'string' && d.message) ||
          (typeof d.error === 'string' && d.error) ||
          (typeof d.detail === 'string' && d.detail)
        if (msg) return <span className="text-xs text-text-2">{msg}</span>
        const pairs = Object.entries(d)
          .filter(([, v]) => v !== null && v !== undefined && v !== '')
          .slice(0, 2)
          .map(([k, v]) => `${k}: ${typeof v === 'object' ? JSON.stringify(v) : String(v)}`)
        return (
          <span className="text-xs text-text-3">
            {pairs.length > 0
              ? pairs.join(' · ')
              : r.outcome === 'denied'
                ? 'Access denied / invalid credentials'
                : '—'}
          </span>
        )
      },
    },
    {
      key: 'ip',
      header: 'IP',
      render: (r) => <span className="font-mono text-2xs">{r.ip ?? '—'}</span>,
    },
  ]

  return (
    <div>
      <PageHeader
        breadcrumb="Administration"
        title="Audit log"
        subtitle="Tamper-evident append-only record of security and configuration events."
        actions={
          <>
            <Button variant="secondary" loading={verifying} onClick={() => void handleVerify()}>
              <ShieldCheck className="h-4 w-4" aria-hidden="true" />
              <span>Verify integrity</span>
            </Button>
            <Button variant="secondary" onClick={() => void handleExport()}>
              <Download className="h-4 w-4" aria-hidden="true" />
              <span>Export CSV</span>
            </Button>
          </>
        }
      />

      {verifyResult && (
        <Banner
          className="mb-4"
          variant={verifyResult.ok ? 'info' : 'danger'}
          title={
            verifyResult.ok
              ? `Hash chain intact (${verifyResult.checked} entries verified)`
              : `Hash chain broken at entry #${verifyResult.first_broken_id}`
          }
        />
      )}

      <div className="mb-4 flex flex-wrap items-end gap-3">
        <div className="w-64">
          <Input
            placeholder="Search actor, action, request ID…"
            value={q}
            onChange={(e) => {
              setQ(e.target.value)
              setPage(1)
            }}
          />
        </div>
        <div className="w-44">
          <Select
            placeholder="All outcomes"
            value={outcome}
            onChange={(e) => {
              setOutcome(e.target.value)
              setPage(1)
            }}
            options={[
              { value: 'allowed', label: 'Allowed' },
              { value: 'denied', label: 'Denied' },
              { value: 'error', label: 'Error' },
            ]}
          />
        </div>
      </div>

      <DataTable
        columns={columns}
        rows={data?.items ?? []}
        rowKey={(r) => String(r.id)}
        loading={isLoading}
        total={data?.total}
        page={page}
        pageSize={pageSize}
        onPageChange={setPage}
        onPageSizeChange={(s) => {
          setPageSize(s)
          setPage(1)
        }}
        onRowClick={(row) => setSelected(row)}
        emptyTitle="No audit entries"
        emptyDescription="Audit events will appear here as actions occur."
      />

      <Drawer
        open={Boolean(selected)}
        onClose={() => setSelected(null)}
        title={selected ? `Audit #${selected.id}: ${selected.action}` : ''}
      >
        {selected && (
          <div className="space-y-3 text-xs">
            <div>
              <p className="text-text-3">Timestamp</p>
              <p className="font-mono text-text">{selected.ts}</p>
            </div>
            <div>
              <p className="text-text-3">Actor</p>
              <p className="text-text">{selected.officer_id ?? 'system'} ({selected.role ?? '—'})</p>
            </div>
            <div>
              <p className="text-text-3">Details</p>
              <pre className="mt-1 overflow-x-auto rounded-sm border border-border bg-surface-2 p-3 font-mono text-2xs text-text">
                {JSON.stringify(selected.details, null, 2)}
              </pre>
            </div>
          </div>
        )}
      </Drawer>
    </div>
  )
}
