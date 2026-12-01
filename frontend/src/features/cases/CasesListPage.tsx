import * as React from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Briefcase, Plus, Search } from 'lucide-react'
import { api } from '../../api/client'
import { useAuthStore } from '../../store/auth'
import { Button } from '../../components/ui/Button'
import { Input } from '../../components/ui/Input'
import { Badge } from '../../components/ui/Badge'
import { EmptyState } from '../../components/common/EmptyState'
import { ErrorState } from '../../components/common/ErrorState'

interface CaseSummary {
  id: string
  case_code: string
  branch_id: string
  branch_name: string | null
  title: string
  category: string | null
  status: string
  priority: string
  sharing_level: string
  analysis_state: string
  lead_officer_name: string | null
  updated_at: string
  counts: { evidence: number; people: number; flags: number; predictions: number }
}

interface OptionItem {
  value: string
  label: string
  is_active?: boolean
}

const ANALYSIS_VARIANT: Record<string, 'neutral' | 'accent' | 'success' | 'warning' | 'danger'> = {
  idle: 'neutral',
  queued: 'accent',
  running: 'accent',
  stale: 'warning',
  failed: 'danger',
}

export function CasesListPage() {
  const navigate = useNavigate()
  const { permissions } = useAuthStore()
  const canCreate = permissions.includes('case.create')

  const [q, setQ] = React.useState('')
  const [status, setStatus] = React.useState('')
  const [category, setCategory] = React.useState('')
  const [analysisState, setAnalysisState] = React.useState('')
  const [mine, setMine] = React.useState(false)

  const statusesQuery = useQuery({
    queryKey: ['config', 'options', 'case_status'],
    queryFn: () => api.get<{ items: OptionItem[] }>('/config/options/case_status'),
  })
  const categoriesQuery = useQuery({
    queryKey: ['config', 'options', 'crime_category'],
    queryFn: () => api.get<{ items: OptionItem[] }>('/config/options/crime_category'),
  })

  const casesQuery = useQuery({
    queryKey: ['cases', { q, status, category, analysisState, mine }],
    queryFn: () => {
      const params = new URLSearchParams()
      if (q.trim()) params.set('q', q.trim())
      if (status) params.set('status', status)
      if (category) params.set('category', category)
      if (analysisState) params.set('analysis_state', analysisState)
      if (mine) params.set('mine', 'true')
      const qs = params.toString()
      return api.get<{ items: CaseSummary[]; total: number }>(`/cases${qs ? `?${qs}` : ''}`)
    },
  })

  const statusOpts = (statusesQuery.data?.items ?? []).filter((o) => o.is_active !== false)
  const categoryOpts = (categoriesQuery.data?.items ?? []).filter((o) => o.is_active !== false)
  const items = casesQuery.data?.items ?? []

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-text">Cases</h1>
          <p className="text-sm text-text-2">Manage investigation cases and evidence pipelines</p>
        </div>
        {canCreate && (
          <Button onClick={() => navigate('/cases/new')}>
            <Plus className="h-4 w-4" aria-hidden="true" />
            New case
          </Button>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-2 rounded-md border border-border bg-surface p-3">
        <div className="relative min-w-[220px] flex-1">
          <Search
            className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-text-3"
            aria-hidden="true"
          />
          <Input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Search title, case code, or person..."
            className="pl-8"
            aria-label="Search cases"
          />
        </div>

        <select
          value={status}
          onChange={(e) => setStatus(e.target.value)}
          aria-label="Filter by status"
          className="h-9 rounded-md border border-border bg-bg px-2.5 text-sm text-text"
        >
          <option value="">All statuses</option>
          {statusOpts.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>

        <select
          value={category}
          onChange={(e) => setCategory(e.target.value)}
          aria-label="Filter by crime type"
          className="h-9 rounded-md border border-border bg-bg px-2.5 text-sm text-text"
        >
          <option value="">All crime types</option>
          {categoryOpts.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>

        <select
          value={analysisState}
          onChange={(e) => setAnalysisState(e.target.value)}
          aria-label="Filter by analysis state"
          className="h-9 rounded-md border border-border bg-bg px-2.5 text-sm text-text"
        >
          <option value="">All analysis states</option>
          <option value="idle">Idle</option>
          <option value="queued">Queued</option>
          <option value="running">Running</option>
          <option value="stale">Stale</option>
          <option value="failed">Failed</option>
        </select>

        <label className="flex items-center gap-1.5 px-2 text-sm text-text-2">
          <input
            type="checkbox"
            checked={mine}
            onChange={(e) => setMine(e.target.checked)}
            className="rounded border-border"
          />
          Assigned to me
        </label>
      </div>

      {casesQuery.isError ? (
        <ErrorState
          message={casesQuery.error instanceof Error ? casesQuery.error.message : 'Could not load cases'}
          onRetry={() => void casesQuery.refetch()}
        />
      ) : items.length === 0 && !casesQuery.isLoading ? (
        <EmptyState
          icon={Briefcase}
          title="No cases yet"
          description="Create a case to start collecting evidence and see its network."
          actionLabel={canCreate ? 'Create case' : undefined}
          onAction={canCreate ? () => navigate('/cases/new') : undefined}
        />
      ) : (
        <div className="overflow-x-auto rounded-md border border-border bg-surface">
          <table className="w-full border-collapse text-left text-sm">
            <thead>
              <tr className="border-b border-border bg-surface-2 text-xs uppercase text-text-3">
                <th className="px-3 py-2.5 font-medium">Case code</th>
                <th className="px-3 py-2.5 font-medium">Title</th>
                <th className="px-3 py-2.5 font-medium">Crime type</th>
                <th className="px-3 py-2.5 font-medium">Status</th>
                <th className="px-3 py-2.5 font-medium">Branch</th>
                <th className="px-3 py-2.5 font-medium">Lead officer</th>
                <th className="px-3 py-2.5 font-medium">People</th>
                <th className="px-3 py-2.5 font-medium">Evidence</th>
                <th className="px-3 py-2.5 font-medium">Analysis</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {items.map((c) => (
                <tr key={c.id} className="hover:bg-surface-2/60">
                  <td className="px-3 py-2.5 font-mono text-xs text-accent">
                    <Link
                      to={`/cases/${encodeURIComponent(c.case_code)}`}
                      className="hover:underline"
                    >
                      {c.case_code}
                    </Link>
                  </td>
                  <td className="px-3 py-2.5 font-medium text-text">
                    <Link
                      to={`/cases/${encodeURIComponent(c.case_code)}`}
                      className="hover:underline"
                    >
                      {c.title}
                    </Link>
                  </td>
                  <td className="px-3 py-2.5 text-text-2">{c.category || '—'}</td>
                  <td className="px-3 py-2.5">
                    <Badge variant="neutral">{c.status}</Badge>
                  </td>
                  <td className="px-3 py-2.5 text-text-2">{c.branch_name || '—'}</td>
                  <td className="px-3 py-2.5 text-text-2">{c.lead_officer_name || '—'}</td>
                  <td className="px-3 py-2.5 text-text-2">{c.counts.people}</td>
                  <td className="px-3 py-2.5 text-text-2">{c.counts.evidence}</td>
                  <td className="px-3 py-2.5">
                    <Badge variant={ANALYSIS_VARIANT[c.analysis_state] ?? 'neutral'}>
                      {c.analysis_state}
                    </Badge>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
