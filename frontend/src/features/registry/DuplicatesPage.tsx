import * as React from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { GitMerge } from 'lucide-react'
import { api, HttpError } from '../../api/client'
import type { Page } from '../../api/types'
import { PageHeader } from '../../components/layout/AppShell'
import { Card, CardHeader } from '../../components/ui/Card'
import { Button } from '../../components/ui/Button'
import { Badge, StatusBadge } from '../../components/ui/Badge'
import { EmptyState } from '../../components/common/EmptyState'
import { ConfirmDialog } from '../../components/ui/Dialog'
import { toast } from '../../store/toast'
import { cn } from '../../lib/cn'

interface DupPerson {
  id: string
  person_code: string
  full_name: string
  aliases: string[]
  gender: string | null
  date_of_birth: string | null
  address_text: string | null
  status: string
}

interface DupItem {
  id: string
  score: number
  reasons: { kind: string; value: unknown }[]
  state: string
  person_a: DupPerson
  person_b: DupPerson
}

export function DuplicatesPage() {
  const queryClient = useQueryClient()
  const [selectedIdx, setSelectedIdx] = React.useState(0)
  const [keepId, setKeepId] = React.useState<string>('')
  const [mergeOpen, setMergeOpen] = React.useState(false)

  const { data } = useQuery({
    queryKey: ['duplicates', 'pending'],
    queryFn: () => api.get<Page<DupItem>>('/duplicates?state=pending'),
  })

  const items = data?.items ?? []
  const current = items[selectedIdx] ?? null

  React.useEffect(() => {
    if (current) setKeepId(current.person_a.id)
  }, [current])

  const mergeMutation = useMutation({
    mutationFn: () => {
      if (!current) throw new Error('No candidate')
      return api.post(`/duplicates/${current.id}/merge`, { keep_person_id: keepId })
    },
    onSuccess: () => {
      setMergeOpen(false)
      void queryClient.invalidateQueries({ queryKey: ['duplicates'] })
      void queryClient.invalidateQueries({ queryKey: ['persons'] })
      toast.success('Records merged')
    },
    onError: (err) => {
      toast.error('Merge failed', err instanceof HttpError ? err.message : undefined)
    },
  })

  const rejectMutation = useMutation({
    mutationFn: () => {
      if (!current) throw new Error('No candidate')
      return api.post(`/duplicates/${current.id}/reject`, {})
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['duplicates'] })
      toast.info('Marked as not the same person')
    },
  })

  React.useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!items.length) return
      if (e.key === 'j') setSelectedIdx((i) => Math.min(items.length - 1, i + 1))
      if (e.key === 'k') setSelectedIdx((i) => Math.max(0, i - 1))
      if (e.key === 'm' && current) setMergeOpen(true)
      if (e.key === 'n' && current) rejectMutation.mutate()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [items.length, current, rejectMutation])

  return (
    <div>
      <PageHeader
        breadcrumb="Registry"
        title="Duplicate review"
        subtitle="Compare candidate pairs and merge only when confirmed."
      />

      {items.length === 0 ? (
        <EmptyState
          icon={GitMerge}
          title="No possible duplicates"
          description="New records are checked automatically. Merges are never automatic."
        />
      ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          <Card className="lg:col-span-1">
            <CardHeader title={`Queue (${items.length})`} />
            <ul className="divide-y divide-border">
              {items.map((item, idx) => (
                <li
                  key={item.id}
                  onClick={() => setSelectedIdx(idx)}
                  className={cn(
                    'cursor-pointer px-3 py-2.5 text-xs transition-colors',
                    idx === selectedIdx ? 'bg-accent-soft' : 'hover:bg-surface-2',
                  )}
                >
                  <div className="flex items-center justify-between">
                    <span className="font-medium text-text">
                      {item.person_a.full_name} ↔ {item.person_b.full_name}
                    </span>
                    <Badge variant="warning">{Math.round(item.score * 100)}%</Badge>
                  </div>
                </li>
              ))}
            </ul>
          </Card>

          {current && (
            <Card className="lg:col-span-2 space-y-4">
              <CardHeader
                title="Pair comparison"
                actions={
                  <div className="flex items-center gap-2">
                    <Button variant="secondary" size="sm" onClick={() => rejectMutation.mutate()}>
                      Not the same person
                    </Button>
                    <Button size="sm" onClick={() => setMergeOpen(true)}>
                      <GitMerge className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Merge</span>
                    </Button>
                  </div>
                }
              />

              <div className="flex flex-wrap gap-2">
                {current.reasons.map((r, idx) => (
                  <Badge key={idx} variant="accent">
                    {r.kind}: {String(r.value)}
                  </Badge>
                ))}
              </div>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                {[current.person_a, current.person_b].map((p) => (
                  <div
                    key={p.id}
                    onClick={() => setKeepId(p.id)}
                    className={cn(
                      'cursor-pointer rounded-md border p-4 text-sm space-y-2',
                      keepId === p.id ? 'border-accent bg-accent-soft/30' : 'border-border',
                    )}
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-mono text-xs text-text-2">{p.person_code}</span>
                      {keepId === p.id && <Badge variant="accent">Surviving record</Badge>}
                    </div>
                    <p className="font-semibold text-text">{p.full_name}</p>
                    <StatusBadge status={p.status} />
                    <p className="text-xs text-text-2">DOB: {p.date_of_birth ?? '—'}</p>
                    <p className="text-xs text-text-2">Address: {p.address_text ?? '—'}</p>
                  </div>
                ))}
              </div>
            </Card>
          )}
        </div>
      )}

      {current && (
        <ConfirmDialog
          open={mergeOpen}
          onClose={() => setMergeOpen(false)}
          onConfirm={() => mergeMutation.mutate()}
          loading={mergeMutation.isPending}
          title="Merge duplicate records?"
          description={`Keep ${
            keepId === current.person_a.id ? current.person_a.person_code : current.person_b.person_code
          } and merge the other record into it. This is audited and moves all identifiers and aliases.`}
          confirmLabel="Confirm merge"
        />
      )}
    </div>
  )
}
