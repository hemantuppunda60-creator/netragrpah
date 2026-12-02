import * as React from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Info } from 'lucide-react'
import { api } from '../../api/client'
import { useAuthStore } from '../../store/auth'
import { useToastStore } from '../../store/toast'
import { communityColor } from '../../lib/graph-style'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { EmptyState } from '../../components/common/EmptyState'

interface AttentionItem {
  key: string
  type: string
  name: string
  attention: number
  community: number
  rank: number
  reasons: string[]
  components: { pagerank: number; betweenness: number; degree: number }
}

interface CommunityItem {
  id: number
  size: number
  color_index: number
  top_members: Array<{ key: string; name: string; type: string }>
}

interface PredictionItem {
  id: string
  src: { key: string; name: string; type: string }
  dst: { key: string; name: string; type: string }
  score: number
  method: string
  explanation: string[]
  state: string
  label: string
}

interface FlagItem {
  id: string
  kind: string
  subject: { key: string; label: string }
  score: number | null
  reasons: string[]
  state: string
}

export function InsightsTab({
  caseId,
  onShowInGraph,
}: {
  caseId: string
  onShowInGraph?: (focusKey: string) => void
}) {
  const queryClient = useQueryClient()
  const { permissions } = useAuthStore()
  const pushToast = useToastStore((s) => s.push)
  const [helpCard, setHelpCard] = React.useState<string | null>(null)

  const canReviewPred = permissions.includes('prediction.review')
  const canReviewFlags = permissions.includes('flags.review')

  const attQuery = useQuery({
    queryKey: ['insights', caseId, 'attention'],
    queryFn: () => api.get<AttentionItem[]>(`/cases/${caseId}/attention`),
    enabled: Boolean(caseId),
  })

  const commQuery = useQuery({
    queryKey: ['insights', caseId, 'communities'],
    queryFn: () => api.get<CommunityItem[]>(`/cases/${caseId}/communities`),
    enabled: Boolean(caseId),
  })

  const predQuery = useQuery({
    queryKey: ['insights', caseId, 'predictions'],
    queryFn: () => api.get<PredictionItem[]>(`/cases/${caseId}/predictions`),
    enabled: Boolean(caseId),
  })

  const flagQuery = useQuery({
    queryKey: ['insights', caseId, 'flags'],
    queryFn: () => api.get<FlagItem[]>(`/cases/${caseId}/flags`),
    enabled: Boolean(caseId) && canReviewFlags,
  })

  const predMut = useMutation({
    mutationFn: ({ id, action }: { id: string; action: 'accept' | 'reject' }) =>
      api.post(`/predictions/${id}/${action}`, {}),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['insights', caseId] })
      void queryClient.invalidateQueries({ queryKey: ['graph', caseId] })
      pushToast({ variant: 'success', title: 'Prediction updated' })
    },
  })

  const flagMut = useMutation({
    mutationFn: ({ id, action }: { id: string; action: 'acknowledge' | 'dismiss' }) =>
      api.post(`/flags/${id}/${action}`, {}),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['insights', caseId, 'flags'] })
      pushToast({ variant: 'success', title: 'Flag updated' })
    },
  })

  const attItems = attQuery.data ?? []
  const commItems = commQuery.data ?? []
  const predItems = predQuery.data ?? []
  const flagItems = flagQuery.data ?? []

  if (
    !attQuery.isLoading &&
    attItems.length === 0 &&
    commItems.length === 0 &&
    predItems.length === 0
  ) {
    return (
      <EmptyState
        title="Run an analysis to see insights"
        description="Centrality rankings, communities, and predicted links appear after analysis runs."
      />
    )
  }

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
      {/* 1. Attention ranking */}
      <Card className="p-4 space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-text">
            Entities for review (attention score)
          </h2>
          <button
            type="button"
            onClick={() => setHelpCard(helpCard === 'att' ? null : 'att')}
            className="inline-flex items-center gap-1 text-xs text-accent hover:underline"
          >
            <Info className="h-3.5 w-3.5" />
            How is this calculated?
          </button>
        </div>
        {helpCard === 'att' && (
          <p className="rounded bg-surface-2 p-2.5 text-xs text-text-2">
            Weighted combination of PageRank influence, betweenness bridge score, cross-case
            appearances, and open pattern flags.
          </p>
        )}
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-border text-text-3">
                <th className="py-1.5 pr-2">#</th>
                <th className="py-1.5 pr-2">Entity</th>
                <th className="py-1.5 pr-2">Score</th>
                <th className="py-1.5">Reasons</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {attItems.slice(0, 10).map((it) => (
                <tr key={it.key}>
                  <td className="py-2 pr-2 font-mono text-text-3">{it.rank}</td>
                  <td className="py-2 pr-2">
                    <div className="flex items-center gap-1.5">
                      <span
                        className="inline-block h-2.5 w-2.5 rounded-full"
                        style={{ backgroundColor: communityColor(it.community) }}
                      />
                      <span className="font-medium text-text">{it.name}</span>
                      <Badge variant="neutral">{it.type}</Badge>
                    </div>
                  </td>
                  <td className="py-2 pr-2 font-mono font-semibold text-text">
                    {it.attention.toFixed(2)}
                  </td>
                  <td className="py-2 text-text-2">{it.reasons.join(' · ')}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      {/* 2. Communities */}
      <Card className="p-4 space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-text">Communities ({commItems.length})</h2>
          <button
            type="button"
            onClick={() => setHelpCard(helpCard === 'comm' ? null : 'comm')}
            className="inline-flex items-center gap-1 text-xs text-accent hover:underline"
          >
            <Info className="h-3.5 w-3.5" />
            How is this calculated?
          </button>
        </div>
        {helpCard === 'comm' && (
          <p className="rounded bg-surface-2 p-2.5 text-xs text-text-2">
            Louvain community detection on weighted verified links; IDs remain stable across runs
            when membership overlap is at least 50%.
          </p>
        )}
        {commItems.length === 0 ? (
          <p className="text-xs text-text-3">No multi-node communities detected yet.</p>
        ) : (
          <div className="space-y-2">
            {commItems.map((cm) => (
              <div
                key={cm.id}
                className="rounded border border-border bg-surface-2 p-2.5 text-xs space-y-1"
              >
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2 font-semibold text-text">
                    <span
                      className="inline-block h-3 w-3 rounded-full"
                      style={{ backgroundColor: communityColor(cm.id) }}
                    />
                    Group {cm.id}
                  </div>
                  <Badge variant="neutral">{cm.size} members</Badge>
                </div>
                <div className="text-text-2">
                  Top: {cm.top_members.map((m) => m.name).join(', ')}
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>

      {/* 3. Predicted links */}
      <Card className="p-4 space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-text">
            Predicted links ({predItems.length})
          </h2>
          <button
            type="button"
            onClick={() => setHelpCard(helpCard === 'pred' ? null : 'pred')}
            className="inline-flex items-center gap-1 text-xs text-accent hover:underline"
          >
            <Info className="h-3.5 w-3.5" />
            How is this calculated?
          </button>
        </div>
        {helpCard === 'pred' && (
          <p className="rounded bg-surface-2 p-2.5 text-xs text-text-2">
            Adamic-Adar and Jaccard similarity over shared neighbours in the verified graph. These
            are unverified suggestions until reviewed by an analyst.
          </p>
        )}
        {predItems.length === 0 ? (
          <p className="text-xs text-text-3">No predicted links above the current threshold.</p>
        ) : (
          <div className="space-y-2">
            {predItems.map((pr) => (
              <div
                key={pr.id}
                className="rounded border border-dashed border-accent/50 bg-surface-2 p-2.5 text-xs space-y-1.5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-text">
                    {pr.src.name} ↔ {pr.dst.name}
                  </span>
                  <div className="flex items-center gap-1.5">
                    <Badge variant="accent">Predicted, unverified · {pr.score.toFixed(2)}</Badge>
                    <Badge variant="neutral">{pr.state}</Badge>
                  </div>
                </div>
                <div className="text-text-2">{pr.explanation.join(' · ')}</div>
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {onShowInGraph && (
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => onShowInGraph(pr.src.key)}
                    >
                      Show in graph
                    </Button>
                  )}
                  {canReviewPred && pr.state === 'pending' && (
                    <>
                      <Button
                        size="sm"
                        onClick={() => predMut.mutate({ id: pr.id, action: 'accept' })}
                      >
                        Mark as reviewed
                      </Button>
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => predMut.mutate({ id: pr.id, action: 'reject' })}
                      >
                        Dismiss
                      </Button>
                    </>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>

      {/* 4. Patterns & structural flags */}
      <Card className="p-4 space-y-3">
        <h2 className="text-sm font-semibold text-text">Patterns ({flagItems.length})</h2>
        {flagItems.length === 0 ? (
          <p className="text-xs text-text-3">No structural or pattern flags detected.</p>
        ) : (
          <div className="space-y-2">
            {flagItems.map((fl) => (
              <div
                key={fl.id}
                className="rounded border border-border bg-surface-2 p-2.5 text-xs space-y-1"
              >
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-text">
                    {fl.subject.label}{' '}
                    <Badge variant="warning" className="ml-1">
                      {fl.kind}
                    </Badge>
                  </span>
                  <Badge variant="neutral">{fl.state}</Badge>
                </div>
                <div className="text-text-2">{fl.reasons.join(' · ')}</div>
                {canReviewFlags && fl.state === 'open' && (
                  <div className="flex gap-1.5 pt-1">
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => flagMut.mutate({ id: fl.id, action: 'acknowledge' })}
                    >
                      Acknowledge
                    </Button>
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => flagMut.mutate({ id: fl.id, action: 'dismiss' })}
                    >
                      Dismiss
                    </Button>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  )
}
