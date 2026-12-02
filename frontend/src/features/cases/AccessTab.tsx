import * as React from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../../api/client'
import { Card } from '../../components/ui/Card'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { useToastStore } from '../../store/toast'

interface AccessRequestItem {
  id: string
  requester: { id: string; full_name: string; officer_id: string }
  case: { id: string; case_code: string; branch_name: string }
  reason: string
  state: 'pending' | 'approved' | 'denied' | 'expired' | 'revoked'
  expires_at: string | null
  decision_note: string | null
  created_at: string
}

export function AccessTab({
  caseId,
  sharingLevel,
  canEdit,
  onSharingChange,
}: {
  caseId: string
  sharingLevel: string
  canEdit: boolean
  onSharingChange?: (level: string) => void
}) {
  const qc = useQueryClient()
  const pushToast = useToastStore((s) => s.push)
  const [daysById, setDaysById] = React.useState<Record<string, number>>({})
  const [denyNoteById, setDenyNoteById] = React.useState<Record<string, string>>({})

  const reqQ = useQuery({
    queryKey: ['access-requests', 'case', caseId],
    queryFn: () => api.get<{ items: AccessRequestItem[] }>(`/access-requests?case_id=${caseId}`),
    enabled: Boolean(caseId),
  })

  const approveMut = useMutation({
    mutationFn: ({ id, days }: { id: string; days: number }) =>
      api.post(`/access-requests/${id}/approve`, { days }),
    onSuccess: () => {
      pushToast({ title: 'Access approved', variant: 'success' })
      void qc.invalidateQueries({ queryKey: ['access-requests'] })
    },
  })

  const denyMut = useMutation({
    mutationFn: ({ id, note }: { id: string; note: string }) =>
      api.post(`/access-requests/${id}/deny`, { note }),
    onSuccess: () => {
      pushToast({ title: 'Access declined', variant: 'info' })
      void qc.invalidateQueries({ queryKey: ['access-requests'] })
    },
  })

  const revokeMut = useMutation({
    mutationFn: (id: string) => api.post(`/access-requests/${id}/revoke`, {}),
    onSuccess: () => {
      pushToast({ title: 'Access revoked', variant: 'info' })
      void qc.invalidateQueries({ queryKey: ['access-requests'] })
    },
  })

  const items = reqQ.data?.items ?? []
  const activeGrants = items.filter((r) => r.state === 'approved')
  const pendingReqs = items.filter((r) => r.state === 'pending')

  return (
    <div className="space-y-4">
      <Card className="p-4 space-y-2">
        <h2 className="text-sm font-semibold text-text">Case Sharing Level</h2>
        <div className="flex flex-wrap items-center gap-3 text-xs">
          <span className="text-text-2">Current scope:</span>
          <Badge variant="neutral">{sharingLevel}</Badge>
          {canEdit && onSharingChange && (
            <select
              value={sharingLevel}
              onChange={(e) => onSharingChange(e.target.value)}
              aria-label="Case sharing level"
              className="h-8 rounded-md border border-border bg-bg px-2 text-xs text-text"
            >
              <option value="branch">Branch only</option>
              <option value="district">District</option>
              <option value="state">State</option>
            </select>
          )}
        </div>
      </Card>

      <Card className="p-4 space-y-3">
        <h2 className="text-sm font-semibold text-text">Active Time-Limited Grants ({activeGrants.length})</h2>
        {activeGrants.length === 0 ? (
          <p className="text-xs text-text-3">No active cross-branch grants.</p>
        ) : (
          <div className="space-y-2">
            {activeGrants.map((g) => (
              <div key={g.id} className="flex flex-wrap items-center justify-between gap-2 rounded border border-border bg-surface-2 p-3 text-xs">
                <div>
                  <div className="font-medium text-text">
                    {g.requester.full_name} ({g.requester.officer_id})
                  </div>
                  <div className="text-text-2">
                    Expires: {g.expires_at ? new Date(g.expires_at).toLocaleString() : '—'}
                  </div>
                </div>
                <Button size="sm" variant="danger" onClick={() => revokeMut.mutate(g.id)}>
                  Revoke
                </Button>
              </div>
            ))}
          </div>
        )}
      </Card>

      <Card className="p-4 space-y-3">
        <h2 className="text-sm font-semibold text-text">Pending Requests ({pendingReqs.length})</h2>
        {pendingReqs.length === 0 ? (
          <p className="text-xs text-text-3">No pending access requests for this case.</p>
        ) : (
          <div className="space-y-3">
            {pendingReqs.map((r) => {
              const days = daysById[r.id] ?? 3
              const denyNote = denyNoteById[r.id] ?? ''
              return (
                <div key={r.id} className="rounded border border-border bg-surface-2 p-3 text-xs space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="font-medium text-text">
                      {r.requester.full_name} ({r.requester.officer_id})
                    </span>
                    <span className="text-text-3">{new Date(r.created_at).toLocaleString()}</span>
                  </div>
                  <p className="text-text-2">{r.reason}</p>
                  <div className="flex flex-wrap items-center gap-2">
                    <input
                      type="number"
                      min={1}
                      max={30}
                      value={days}
                      onChange={(e) => setDaysById({ ...daysById, [r.id]: Number(e.target.value) })}
                      className="h-8 w-16 rounded border border-border bg-bg px-2 text-xs text-text"
                      aria-label="Grant duration days"
                    />
                    <Button size="sm" onClick={() => approveMut.mutate({ id: r.id, days })}>
                      Approve for {days} days
                    </Button>
                    <input
                      type="text"
                      placeholder="Decline reason…"
                      value={denyNote}
                      onChange={(e) => setDenyNoteById({ ...denyNoteById, [r.id]: e.target.value })}
                      className="h-8 rounded border border-border bg-bg px-2 text-xs text-text"
                    />
                    <Button
                      size="sm"
                      variant="secondary"
                      disabled={denyNote.trim().length < 3}
                      onClick={() => denyMut.mutate({ id: r.id, note: denyNote.trim() })}
                    >
                      Decline
                    </Button>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </Card>
    </div>
  )
}
