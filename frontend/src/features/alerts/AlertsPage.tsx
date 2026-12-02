import * as React from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../../api/client'
import { Card } from '../../components/ui/Card'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { EmptyState } from '../../components/common/EmptyState'
import { useToastStore } from '../../store/toast'

interface AlertItem {
  id: string
  case: { id: string; case_code: string; title: string }
  entity_type: string
  masked_value: string
  matched_branch: { id: string; name: string }
  matched_sharing_level: string
  can_open: boolean
  matched_case?: { id: string; case_code: string; title: string }
  state: 'open' | 'seen' | 'requested' | 'dismissed'
  created_at: string
}

export function AlertsPage() {
  const qc = useQueryClient()
  const pushToast = useToastStore((s) => s.push)
  const [stateFilter, setStateFilter] = React.useState('')
  const [requestAlertId, setRequestAlertId] = React.useState<string | null>(null)
  const [reason, setReason] = React.useState('')

  const alertsQ = useQuery({
    queryKey: ['alerts', stateFilter],
    queryFn: () => {
      const qs = stateFilter ? `?state=${encodeURIComponent(stateFilter)}` : ''
      return api.get<{ items: AlertItem[]; total: number }>(`/alerts${qs}`)
    },
  })

  const seenMut = useMutation({
    mutationFn: (id: string) => api.post(`/alerts/${id}/seen`, {}),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['alerts'] }),
  })

  const dismissMut = useMutation({
    mutationFn: (id: string) => api.post(`/alerts/${id}/dismiss`, {}),
    onSuccess: () => {
      pushToast({ title: 'Alert dismissed', variant: 'info' })
      void qc.invalidateQueries({ queryKey: ['alerts'] })
    },
  })

  const reqMut = useMutation({
    mutationFn: ({ alert_id, reasonText }: { alert_id: string; reasonText: string }) =>
      api.post('/access-requests', { alert_id, reason: reasonText }),
    onSuccess: () => {
      pushToast({ title: 'Access request submitted', variant: 'success' })
      setRequestAlertId(null)
      setReason('')
      void qc.invalidateQueries({ queryKey: ['alerts'] })
      void qc.invalidateQueries({ queryKey: ['access-requests'] })
    },
  })

  const items = alertsQ.data?.items ?? []

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-lg font-semibold text-text">Cross-Branch Alerts</h1>
          <p className="text-xs text-text-2">
            Limited notices when an entity in your case appears in another branch.
          </p>
        </div>
        <select
          value={stateFilter}
          onChange={(e) => setStateFilter(e.target.value)}
          aria-label="Filter alert status"
          className="h-9 rounded-md border border-border bg-surface px-3 text-xs text-text"
        >
          <option value="">All statuses</option>
          <option value="open">New</option>
          <option value="seen">Seen</option>
          <option value="requested">Requested</option>
          <option value="dismissed">Dismissed</option>
        </select>
      </div>

      {alertsQ.isLoading ? (
        <Card className="p-6 text-sm text-text-2">Loading alerts…</Card>
      ) : items.length === 0 ? (
        <EmptyState
          title="No alerts"
          description="You will be told when something in your cases overlaps with other branches."
        />
      ) : (
        <div className="space-y-3">
          {items.map((a) => (
            <Card key={a.id} className="p-4 space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Badge variant="neutral">{a.entity_type}</Badge>
                  <span className="font-mono text-xs text-text">{a.masked_value}</span>
                  <Badge variant={a.state === 'open' ? 'warning' : 'neutral'}>{a.state}</Badge>
                </div>
                <span className="text-xs text-text-3">
                  {new Date(a.created_at).toLocaleString()}
                </span>
              </div>
              <p className="text-sm text-text">
                An entity in your case <span className="font-semibold">{a.case.case_code}</span> also
                appears in a case in <span className="font-semibold">{a.matched_branch.name}</span>.
              </p>
              <div className="flex flex-wrap items-center gap-2">
                {a.can_open && a.matched_case ? (
                  <Link
                    to={`/cases/${encodeURIComponent(a.matched_case.case_code)}`}
                    className="text-xs font-medium text-accent hover:underline"
                  >
                    Open {a.matched_case.case_code}
                  </Link>
                ) : (
                  a.state !== 'requested' &&
                  a.state !== 'dismissed' && (
                    <Button size="sm" onClick={() => setRequestAlertId(a.id)}>
                      Request access
                    </Button>
                  )
                )}
                {a.state === 'open' && (
                  <Button size="sm" variant="secondary" onClick={() => seenMut.mutate(a.id)}>
                    Mark as seen
                  </Button>
                )}
                {a.state !== 'dismissed' && (
                  <Button size="sm" variant="ghost" onClick={() => dismissMut.mutate(a.id)}>
                    Dismiss
                  </Button>
                )}
              </div>

              {requestAlertId === a.id && (
                <div className="mt-2 rounded border border-border bg-surface-2 p-3 space-y-2">
                  <label className="block text-xs font-medium text-text">
                    Reason for access (at least 20 characters)
                  </label>
                  <textarea
                    rows={3}
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                    className="w-full rounded border border-border bg-bg p-2 text-xs text-text"
                    placeholder="Explain why cross-branch access is needed…"
                  />
                  <div className="flex gap-2">
                    <Button
                      size="sm"
                      disabled={reason.trim().length < 20 || reqMut.isPending}
                      onClick={() => reqMut.mutate({ alert_id: a.id, reasonText: reason.trim() })}
                    >
                      Submit request
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => {
                        setRequestAlertId(null)
                        setReason('')
                      }}
                    >
                      Cancel
                    </Button>
                  </div>
                </div>
              )}
            </Card>
          ))}
        </div>
      )}
    </div>
  )
}
