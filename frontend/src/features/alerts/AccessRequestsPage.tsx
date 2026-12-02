import * as React from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../../api/client'
import { useAuthStore } from '../../store/auth'
import { Card } from '../../components/ui/Card'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { EmptyState } from '../../components/common/EmptyState'
import { useToastStore } from '../../store/toast'

interface AccessRequestItem {
  id: string
  requester: { id: string; full_name: string; officer_id: string }
  case: { id: string; case_code: string; branch_name: string; title?: string }
  reason: string
  state: 'pending' | 'approved' | 'denied' | 'expired' | 'revoked'
  expires_at: string | null
  decision_note: string | null
  created_at: string
}

export function AccessRequestsPage() {
  const { permissions } = useAuthStore()
  const canApprove = permissions.includes('access.approve')
  const [tab, setTab] = React.useState<'mine' | 'approve'>('mine')
  const [daysById, setDaysById] = React.useState<Record<string, number>>({})
  const [denyNoteById, setDenyNoteById] = React.useState<Record<string, string>>({})
  const qc = useQueryClient()
  const pushToast = useToastStore((s) => s.push)

  const q = useQuery({
    queryKey: ['access-requests', tab],
    queryFn: () =>
      api.get<{ items: AccessRequestItem[] }>(
        tab === 'mine' ? '/access-requests?mine=true' : '/access-requests?to_decide=true'
      ),
  })

  const approveMut = useMutation({
    mutationFn: ({ id, days }: { id: string; days: number }) =>
      api.post(`/access-requests/${id}/approve`, { days }),
    onSuccess: () => {
      pushToast({ title: 'Request approved', variant: 'success' })
      void qc.invalidateQueries({ queryKey: ['access-requests'] })
    },
  })

  const denyMut = useMutation({
    mutationFn: ({ id, note }: { id: string; note: string }) =>
      api.post(`/access-requests/${id}/deny`, { note }),
    onSuccess: () => {
      pushToast({ title: 'Request declined', variant: 'info' })
      void qc.invalidateQueries({ queryKey: ['access-requests'] })
    },
  })

  const items = q.data?.items ?? []

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-lg font-semibold text-text">Access Requests</h1>
        <div className="flex gap-2">
          <Button
            size="sm"
            variant={tab === 'mine' ? 'primary' : 'secondary'}
            onClick={() => setTab('mine')}
          >
            My requests
          </Button>
          {canApprove && (
            <Button
              size="sm"
              variant={tab === 'approve' ? 'primary' : 'secondary'}
              onClick={() => setTab('approve')}
            >
              To approve
            </Button>
          )}
        </div>
      </div>

      {q.isLoading ? (
        <Card className="p-6 text-sm text-text-2">Loading access requests…</Card>
      ) : items.length === 0 ? (
        <EmptyState
          title={tab === 'mine' ? 'No access requests yet' : 'Nothing to approve'}
          description={
            tab === 'mine'
              ? 'Requests you submit from cross-branch alerts appear here.'
              : 'Incoming cross-branch access requests for your branch appear here.'
          }
        />
      ) : (
        <div className="space-y-3">
          {items.map((r) => {
            const days = daysById[r.id] ?? 3
            const denyNote = denyNoteById[r.id] ?? ''
            return (
              <Card key={r.id} className="p-4 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2 text-sm font-medium text-text">
                    <span>{r.case.case_code}</span>
                    <span className="text-xs text-text-3">({r.case.branch_name})</span>
                    <Badge variant={r.state === 'approved' ? 'success' : 'neutral'}>{r.state}</Badge>
                  </div>
                  <span className="text-xs text-text-3">
                    {new Date(r.created_at).toLocaleString()}
                  </span>
                </div>
                <p className="text-xs text-text-2">{r.reason}</p>
                {r.expires_at && (
                  <div className="text-xs text-text-3">
                    Expires: {new Date(r.expires_at).toLocaleString()}
                  </div>
                )}
                {tab === 'approve' && r.state === 'pending' && (
                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <span className="text-xs text-text-2">
                      Requester: {r.requester.full_name} ({r.requester.officer_id})
                    </span>
                    <input
                      type="number"
                      min={1}
                      max={30}
                      value={days}
                      onChange={(e) => setDaysById({ ...daysById, [r.id]: Number(e.target.value) })}
                      className="h-8 w-16 rounded border border-border bg-bg px-2 text-xs text-text"
                      aria-label="Duration days"
                    />
                    <Button size="sm" onClick={() => approveMut.mutate({ id: r.id, days })}>
                      Approve ({days}d)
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
                )}
              </Card>
            )
          })}
        </div>
      )}
    </div>
  )
}
