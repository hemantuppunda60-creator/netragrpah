import * as React from 'react'
import { useQuery } from '@tanstack/react-query'
import { useSearchParams } from 'react-router-dom'
import { api } from '../../api/client'
import { Card } from '../../components/ui/Card'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { EmptyState } from '../../components/common/EmptyState'

interface TimelineBucket {
  start: string
  count_calls: number
  count_txns: number
  count_other: number
}

interface TimelineEvent {
  id: string
  lane: 'calls' | 'money' | 'locations' | 'documents'
  ts: string
  label: string
  evidence_id: string | null
}

interface TimelineResponse {
  min: string | null
  max: string | null
  bucket: string
  buckets: TimelineBucket[]
  events: TimelineEvent[]
}

const LANES: Array<{ key: TimelineEvent['lane']; label: string; color: string; y: number }> = [
  { key: 'calls', label: 'Calls', color: '#3b82f6', y: 28 },
  { key: 'money', label: 'Money', color: '#10b981', y: 62 },
  { key: 'locations', label: 'Locations', color: '#f59e0b', y: 96 },
  { key: 'documents', label: 'Documents', color: '#8b5cf6', y: 130 },
]

export function TimelineTab({ caseId }: { caseId: string }) {
  const [searchParams, setSearchParams] = useSearchParams()
  const [laneFilter, setLaneFilter] = React.useState<string>('all')

  const q = useQuery({
    queryKey: ['case', caseId, 'timeline'],
    queryFn: () => api.get<TimelineResponse>(`/cases/${caseId}/graph/timeline`),
    enabled: Boolean(caseId),
  })

  const data = q.data
  const minMs = data?.min ? new Date(data.min).getTime() : 0
  const maxMs = data?.max ? new Date(data.max).getTime() : 0

  const urlFrom = searchParams.get('from')
  const urlTo = searchParams.get('to')
  const fromMs = urlFrom ? new Date(urlFrom).getTime() : minMs
  const toMs = urlTo ? new Date(urlTo).getTime() : maxMs

  const updateRange = (newFrom: number, newTo: number) => {
    const next = new URLSearchParams(searchParams)
    next.set('from', new Date(newFrom).toISOString())
    next.set('to', new Date(newTo).toISOString())
    setSearchParams(next, { replace: true })
  }

  const clearRange = () => {
    const next = new URLSearchParams(searchParams)
    next.delete('from')
    next.delete('to')
    setSearchParams(next, { replace: true })
  }

  if (q.isLoading) {
    return <Card className="p-6 text-sm text-text-2">Loading timeline…</Card>
  }

  if (!data || !data.min || !data.max || data.events.length === 0) {
    return (
      <EmptyState
        title="No dated events yet"
        description="Events appear when call records, transactions or dated documents are added."
      />
    )
  }

  const span = Math.max(1, maxMs - minMs)
  const filteredEvents = data.events.filter((ev) => {
    const t = new Date(ev.ts).getTime()
    const inTime = t >= fromMs && t <= toMs
    const inLane = laneFilter === 'all' || ev.lane === laneFilter
    return inTime && inLane
  })

  const brushLeftPct = Math.max(0, Math.min(100, ((fromMs - minMs) / span) * 100))
  const brushRightPct = Math.max(0, Math.min(100, ((toMs - minMs) / span) * 100))

  return (
    <div className="space-y-4">
      <Card className="p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-text">Case Timeline</h2>
            <p className="text-xs text-text-2">
              {new Date(data.min).toLocaleDateString()} – {new Date(data.max).toLocaleDateString()} ({data.bucket} buckets)
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {(['all', 'calls', 'money', 'locations', 'documents'] as const).map((ln) => (
              <Button
                key={ln}
                size="sm"
                variant={laneFilter === ln ? 'primary' : 'secondary'}
                onClick={() => setLaneFilter(ln)}
              >
                {ln === 'all' ? 'All lanes' : ln}
              </Button>
            ))}
            {(urlFrom || urlTo) && (
              <Button size="sm" variant="ghost" onClick={clearRange}>
                Reset brush
              </Button>
            )}
          </div>
        </div>

        <div className="overflow-x-auto">
          <svg
            viewBox="0 0 800 160"
            className="w-full min-w-[560px] h-44 rounded border border-border bg-surface-2"
            role="img"
            aria-label="Multi-lane case timeline"
          >
            {/* Brush highlight */}
            <rect
              x={80 + (brushLeftPct / 100) * 700}
              y={8}
              width={Math.max(4, ((brushRightPct - brushLeftPct) / 100) * 700)}
              height={140}
              fill="rgba(59, 130, 246, 0.08)"
              stroke="rgba(59, 130, 246, 0.35)"
              strokeWidth={1}
            />
            {LANES.map((lane) => (
              <g key={lane.key}>
                <text x={10} y={lane.y + 4} fontSize={11} fill="currentColor" className="text-text-2">
                  {lane.label}
                </text>
                <line x1={80} y1={lane.y} x2={780} y2={lane.y} stroke="rgba(148,163,184,0.3)" strokeWidth={1} />
                {data.events
                  .filter((e) => e.lane === lane.key)
                  .map((e) => {
                    const t = new Date(e.ts).getTime()
                    const x = 80 + ((t - minMs) / span) * 700
                    const active = t >= fromMs && t <= toMs
                    return (
                      <circle
                        key={e.id}
                        cx={x}
                        cy={lane.y}
                        r={4.5}
                        fill={lane.color}
                        opacity={active ? 0.95 : 0.25}
                      >
                        <title>{`${e.label} (${new Date(e.ts).toLocaleString()})`}</title>
                      </circle>
                    )
                  })}
              </g>
            ))}
          </svg>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 text-xs">
          <label className="flex flex-col gap-1 text-text-2">
            From: {new Date(fromMs).toLocaleString()}
            <input
              type="range"
              min={minMs}
              max={maxMs}
              value={Math.min(fromMs, toMs)}
              onChange={(e) => updateRange(Number(e.target.value), toMs)}
              aria-label="Timeline range start"
            />
          </label>
          <label className="flex flex-col gap-1 text-text-2">
            To: {new Date(toMs).toLocaleString()}
            <input
              type="range"
              min={minMs}
              max={maxMs}
              value={Math.max(fromMs, toMs)}
              onChange={(e) => updateRange(fromMs, Number(e.target.value))}
              aria-label="Timeline range end"
            />
          </label>
        </div>
      </Card>

      <Card className="p-4 space-y-2">
        <h3 className="text-sm font-semibold text-text">Dated Events ({filteredEvents.length})</h3>
        <div className="divide-y divide-border">
          {filteredEvents.slice(0, 100).map((ev) => (
            <div key={ev.id} className="flex items-center justify-between py-2 text-xs">
              <div className="flex items-center gap-2">
                <Badge variant="neutral">{ev.lane}</Badge>
                <span className="text-text">{ev.label}</span>
              </div>
              <span className="text-text-3 tabular-nums">{new Date(ev.ts).toLocaleString()}</span>
            </div>
          ))}
        </div>
      </Card>
    </div>
  )
}
