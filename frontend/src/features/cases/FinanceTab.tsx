import * as React from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from '../../api/client'
import { Card } from '../../components/ui/Card'
import { StatCard } from '../../components/common/StatCard'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { EmptyState } from '../../components/common/EmptyState'

interface FinanceSummary {
  total_volume: number
  txn_count: number
  account_count: number
  flagged_count: number
  by_kind: Record<string, number>
  by_channel: Array<{ channel: string; count: number; volume: number }>
  monthly: Array<{ month: string; volume: number }>
  rules_in_use: Record<string, number>
}

interface FinanceTxn {
  id: string
  txn_ref: string | null
  from_account: string | null
  to_account: string | null
  amount: number
  currency: string
  txn_time: string
  channel: string | null
  description: string | null
  flag_ids: string[]
}

interface FinanceTrail {
  nodes: Array<{ key: string; type: string; label: string; is_seed: boolean }>
  edges: Array<{
    id: string
    source: string
    target: string
    amount: number
    count: number
    flagged: boolean
  }>
  truncated: boolean
  total_flows: number
}

interface FlagItem {
  id: string
  kind: string
  subject: { key: string; label: string }
  score: number | null
  reasons: string[]
  data: { accounts?: string[]; txn_ids?: string[] }
  state: string
}

function formatINR(val: number): string {
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 0,
  }).format(val)
}

export function FinanceTab({
  caseId,
  onOpenInGraph,
}: {
  caseId: string
  onOpenInGraph?: (accounts: string[]) => void
}) {
  const [flaggedOnly, setFlaggedOnly] = React.useState(false)
  const [accountFilter, setAccountFilter] = React.useState('')
  const [showRules, setShowRules] = React.useState(false)

  const summaryQ = useQuery({
    queryKey: ['case', caseId, 'finance', 'summary'],
    queryFn: () => api.get<FinanceSummary>(`/cases/${caseId}/finance/summary`),
    enabled: Boolean(caseId),
  })

  const txnsQ = useQuery({
    queryKey: ['case', caseId, 'finance', 'txns', flaggedOnly, accountFilter],
    queryFn: () => {
      const qs = new URLSearchParams()
      if (flaggedOnly) qs.set('flagged', 'true')
      if (accountFilter.trim()) qs.set('account', accountFilter.trim())
      return api.get<{ items: FinanceTxn[]; total: number }>(
        `/cases/${caseId}/finance/transactions?${qs.toString()}`
      )
    },
    enabled: Boolean(caseId),
  })

  const trailQ = useQuery({
    queryKey: ['case', caseId, 'finance', 'trail', accountFilter],
    queryFn: () => {
      const qs = accountFilter.trim() ? `?account=${encodeURIComponent(accountFilter.trim())}` : ''
      return api.get<FinanceTrail>(`/cases/${caseId}/finance/trail${qs}`)
    },
    enabled: Boolean(caseId),
  })

  const flagsQ = useQuery({
    queryKey: ['case', caseId, 'flags'],
    queryFn: () => api.get<FlagItem[]>(`/cases/${caseId}/flags`),
    enabled: Boolean(caseId),
  })

  if (summaryQ.isLoading) {
    return <Card className="p-6 text-sm text-text-2">Loading financial data…</Card>
  }

  const sum = summaryQ.data
  if (!sum || sum.txn_count === 0) {
    return (
      <EmptyState
        title="No transactions yet"
        description="Add bank statements to look for unusual money movement."
      />
    )
  }

  const financeFlags = (flagsQ.data ?? []).filter((f) =>
    ['structuring', 'pass_through', 'fan_in', 'fan_out', 'loop'].includes(f.kind)
  )
  const trail = trailQ.data
  const maxAmt = Math.max(1, ...(trail?.edges ?? []).map((e) => e.amount))

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <StatCard title="Total volume" value={formatINR(sum.total_volume)} />
        <StatCard title="Transactions" value={sum.txn_count} />
        <StatCard title="Accounts" value={sum.account_count} />
        <StatCard title="Flagged txns" value={sum.flagged_count} />
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          <Card className="p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-text">Money Flow Diagram</h2>
              {trail?.truncated && (
                <span className="text-xs text-text-3">
                  Showing top 30 of {trail.total_flows} flows
                </span>
              )}
            </div>
            <div className="overflow-x-auto">
              <svg
                viewBox="0 0 700 220"
                className="w-full min-w-[480px] h-52 rounded border border-border bg-surface-2"
                role="img"
                aria-label="Account money flow diagram"
              >
                {(trail?.edges ?? []).slice(0, 12).map((edge, i) => {
                  const y = 20 + i * 16
                  const w = Math.max(1.5, (edge.amount / maxAmt) * 8)
                  return (
                    <g key={edge.id}>
                      <text x={12} y={y + 4} fontSize={10} fill="currentColor" className="text-text-2">
                        {edge.source.replace(/^A:/, '')}
                      </text>
                      <line
                        x1={165}
                        y1={y}
                        x2={455}
                        y2={y}
                        stroke={edge.flagged ? '#ef4444' : '#3b82f6'}
                        strokeWidth={w}
                        strokeOpacity={0.75}
                      />
                      <text x={310} y={y - 3} fontSize={9} textAnchor="middle" fill="currentColor" className="text-text-2">
                        {formatINR(edge.amount)} ({edge.count})
                      </text>
                      <text x={470} y={y + 4} fontSize={10} fill="currentColor" className="text-text-2">
                        {edge.target.replace(/^A:/, '')}
                      </text>
                    </g>
                  )
                })}
              </svg>
            </div>
          </Card>

          <Card className="p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-text">Transactions Ledger</h2>
              <div className="flex flex-wrap items-center gap-2">
                <input
                  type="text"
                  value={accountFilter}
                  onChange={(e) => setAccountFilter(e.target.value)}
                  placeholder="Filter account…"
                  className="h-8 rounded-md border border-border bg-bg px-2.5 text-xs text-text"
                />
                <Button
                  size="sm"
                  variant={flaggedOnly ? 'primary' : 'secondary'}
                  onClick={() => setFlaggedOnly((v) => !v)}
                >
                  {flaggedOnly ? 'Flagged only' : 'All transactions'}
                </Button>
              </div>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border text-text-3">
                  <tr>
                    <th className="py-2 pr-2">Date</th>
                    <th className="py-2 pr-2">From</th>
                    <th className="py-2 pr-2">To</th>
                    <th className="py-2 pr-2">Amount</th>
                    <th className="py-2 pr-2">Mode</th>
                    <th className="py-2">Flags</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {(txnsQ.data?.items ?? []).map((t) => (
                    <tr key={t.id}>
                      <td className="py-2 pr-2 text-text-2 tabular-nums">
                        {new Date(t.txn_time).toLocaleDateString()}
                      </td>
                      <td className="py-2 pr-2 font-mono text-text">{t.from_account ?? '—'}</td>
                      <td className="py-2 pr-2 font-mono text-text">{t.to_account ?? '—'}</td>
                      <td className="py-2 pr-2 font-medium text-text tabular-nums">
                        {formatINR(t.amount)}
                      </td>
                      <td className="py-2 pr-2 text-text-2">{t.channel ?? '—'}</td>
                      <td className="py-2">
                        {t.flag_ids.length > 0 ? (
                          <Badge variant="warning">{t.flag_ids.length} flag(s)</Badge>
                        ) : (
                          <span className="text-text-3">—</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </div>

        <div className="space-y-4">
          <Card className="p-4 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-text">Detected Patterns</h2>
              <Button size="sm" variant="ghost" onClick={() => setShowRules((v) => !v)}>
                Rules in use
              </Button>
            </div>
            {showRules && (
              <div className="rounded border border-border bg-surface-2 p-2.5 text-xs space-y-1">
                {Object.entries(sum.rules_in_use).map(([k, v]) => (
                  <div key={k} className="flex justify-between text-text-2">
                    <span>{k}</span>
                    <span className="font-mono text-text">{String(v)}</span>
                  </div>
                ))}
              </div>
            )}
            {financeFlags.length === 0 ? (
              <p className="text-xs text-text-3">No financial patterns flagged for the current thresholds.</p>
            ) : (
              <div className="space-y-2.5">
                {financeFlags.map((fl) => (
                  <div key={fl.id} className="rounded border border-border bg-surface-2 p-3 text-xs space-y-1.5">
                    <div className="flex items-center justify-between">
                      <Badge variant="warning">{fl.kind}</Badge>
                      <span className="text-text-3">score {fl.score ?? '—'}</span>
                    </div>
                    <p className="text-text">{fl.reasons[0] ?? 'Pattern matched'}</p>
                    <div className="flex flex-wrap gap-1">
                      {(fl.data?.accounts ?? []).map((acct) => (
                        <Badge key={acct} variant="neutral">
                          {acct}
                        </Badge>
                      ))}
                    </div>
                    {onOpenInGraph && (
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => onOpenInGraph(fl.data?.accounts ?? [fl.subject.label])}
                      >
                        Open in graph
                      </Button>
                    )}
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>
      </div>
    </div>
  )
}
