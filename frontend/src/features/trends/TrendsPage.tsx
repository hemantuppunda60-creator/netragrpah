import * as React from 'react'
import { useQuery } from '@tanstack/react-query'
import { MapContainer, TileLayer, CircleMarker, Popup, useMap } from 'react-leaflet'
import 'leaflet/dist/leaflet.css'
import { api } from '../../api/client'
import { Card } from '../../components/ui/Card'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { EmptyState } from '../../components/common/EmptyState'
import { useAuthStore } from '../../store/auth'

interface TrendsResponse {
  series: Array<{ period: string; count: number }>
  by_category: Array<{ category: string; label: string; count: number }>
  by_branch: Array<{ branch_id: string; name: string; count: number }>
  by_status: Array<{ status: string; label: string; count: number }>
  day_hour_grid: number[][]
  forecast: {
    enough_history: boolean
    expected_next_month: number | null
    next_period: string | null
    label?: string
  }
}

interface HotspotsResponse {
  cells: Array<{ lat: number; lng: number; count: number; rising: boolean; ratio: number }>
  top_areas: Array<{ label: string; count: number; ratio: number }>
  points: Array<{ lat: number; lng: number; case_code?: string; title?: string; category: string }>
  unlocated: number
  grid_km: number
}

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

function MapSizeSync({ center }: { center: [number, number] }) {
  const map = useMap()
  React.useEffect(() => {
    map.setView(center, map.getZoom())
    const id = window.setTimeout(() => map.invalidateSize(), 150)
    return () => window.clearTimeout(id)
  }, [map, center])
  return null
}

export function TrendsPage() {
  const { settings } = useAuthStore()
  const [group, setGroup] = React.useState<'month' | 'week'>('month')
  const [category, setCategory] = React.useState('')
  const [mapMode, setMapMode] = React.useState<'hotspots' | 'cases'>('hotspots')

  const tileUrl =
    (typeof settings?.map_tile_url === 'string' && settings.map_tile_url) ||
    'https://tile.openstreetmap.org/{z}/{x}/{y}.png'

  const trendsQ = useQuery({
    queryKey: ['analytics', 'trends', group, category],
    queryFn: () => {
      const qs = new URLSearchParams({ group })
      if (category) qs.set('category', category)
      return api.get<TrendsResponse>(`/analytics/trends?${qs.toString()}`)
    },
  })

  const hotspotsQ = useQuery({
    queryKey: ['analytics', 'hotspots', category],
    queryFn: () => {
      const qs = category ? `?category=${encodeURIComponent(category)}` : ''
      return api.get<HotspotsResponse>(`/analytics/hotspots${qs}`)
    },
  })

  const trends = trendsQ.data
  const hotspots = hotspotsQ.data
  const maxSeries = Math.max(
    1,
    ...(trends?.series ?? []).map((s) => s.count),
    trends?.forecast?.expected_next_month ?? 0
  )
  const maxCat = Math.max(1, ...(trends?.by_category ?? []).map((c) => c.count))

  const center: [number, number] =
    hotspots?.points && hotspots.points.length > 0
      ? [hotspots.points[0].lat, hotspots.points[0].lng]
      : [12.9716, 77.5946]

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-lg font-semibold text-text">Trends & Hotspots</h1>
          <p className="text-xs text-text-2">Computed from cases in your accessible scope only.</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <input
            type="text"
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            placeholder="Filter category…"
            className="h-8 rounded-md border border-border bg-surface px-2.5 text-xs text-text"
          />
          <Button
            size="sm"
            variant={group === 'month' ? 'primary' : 'secondary'}
            onClick={() => setGroup('month')}
          >
            Month
          </Button>
          <Button
            size="sm"
            variant={group === 'week' ? 'primary' : 'secondary'}
            onClick={() => setGroup('week')}
          >
            Week
          </Button>
        </div>
      </div>

      {trendsQ.isLoading ? (
        <Card className="p-6 text-sm text-text-2">Loading trends…</Card>
      ) : !trends || trends.series.length === 0 ? (
        <EmptyState
          title="Not enough data yet"
          description="Trends appear as cases with dates and locations are recorded."
        />
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <Card className="p-4 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-text">Cases Over Time</h2>
              {trends.forecast.enough_history ? (
                <Badge variant="accent">
                  Forecast ({trends.forecast.next_period}): {trends.forecast.expected_next_month}
                </Badge>
              ) : (
                <span className="text-xs text-text-3">Not enough history for a forecast</span>
              )}
            </div>
            <svg viewBox="0 0 520 150" className="w-full h-36 rounded border border-border bg-surface-2">
              {trends.series.map((pt, i) => {
                const x = 30 + (i / Math.max(1, trends.series.length)) * 450
                const y = 125 - (pt.count / maxSeries) * 95
                return (
                  <g key={pt.period}>
                    <circle cx={x} cy={y} r={4} fill="#3b82f6">
                      <title>{`${pt.period}: ${pt.count}`}</title>
                    </circle>
                    <text x={x} y={142} fontSize={8} textAnchor="middle" fill="currentColor" className="text-text-3">
                      {pt.period.slice(2)}
                    </text>
                  </g>
                )
              })}
              {trends.forecast.enough_history && trends.forecast.expected_next_month !== null && (
                <circle
                  cx={485}
                  cy={125 - (trends.forecast.expected_next_month / maxSeries) * 95}
                  r={5}
                  fill="none"
                  stroke="#f59e0b"
                  strokeWidth={2}
                  strokeDasharray="2 2"
                />
              )}
            </svg>
            {trends.forecast.enough_history && (
              <p className="text-[11px] text-text-3">{trends.forecast.label}</p>
            )}
          </Card>

          <Card className="p-4 space-y-3">
            <h2 className="text-sm font-semibold text-text">By Crime Category</h2>
            <div className="space-y-2 text-xs">
              {trends.by_category.map((c) => (
                <div key={c.category} className="space-y-1">
                  <div className="flex justify-between">
                    <span className="text-text">{c.label || c.category || 'Uncategorised'}</span>
                    <span className="font-mono text-text-2">{c.count}</span>
                  </div>
                  <div className="h-2 rounded bg-surface-2 overflow-hidden">
                    <div
                      className="h-full bg-accent"
                      style={{ width: `${(c.count / maxCat) * 100}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          </Card>

          <Card className="p-4 space-y-3">
            <h2 className="text-sm font-semibold text-text">Day-of-Week × Hour Grid</h2>
            <div className="space-y-1 overflow-x-auto">
              {trends.day_hour_grid.map((row, di) => (
                <div key={DAYS[di]} className="flex items-center gap-1 text-[10px]">
                  <span className="w-7 text-text-3">{DAYS[di]}</span>
                  {row.map((cnt, hi) => (
                    <div
                      key={hi}
                      title={`${DAYS[di]} ${hi}:00 — ${cnt}`}
                      className="h-3.5 w-3.5 rounded-sm"
                      style={{
                        backgroundColor: cnt > 0 ? `rgba(59, 130, 246, ${Math.min(1, 0.25 + cnt * 0.25)})` : 'rgba(148,163,184,0.12)',
                      }}
                    />
                  ))}
                </div>
              ))}
            </div>
          </Card>

          <Card className="p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-text">Hotspot Map</h2>
              <div className="flex items-center gap-2">
                {hotspots && hotspots.unlocated > 0 && (
                  <span className="text-xs text-text-3">{hotspots.unlocated} unlocated</span>
                )}
                <Button
                  size="sm"
                  variant={mapMode === 'hotspots' ? 'primary' : 'secondary'}
                  onClick={() => setMapMode('hotspots')}
                >
                  Hotspots
                </Button>
                <Button
                  size="sm"
                  variant={mapMode === 'cases' ? 'primary' : 'secondary'}
                  onClick={() => setMapMode('cases')}
                >
                  Cases
                </Button>
              </div>
            </div>
            <div className="h-64 w-full overflow-hidden rounded border border-border">
              <MapContainer center={center} zoom={7} className="h-full w-full">
                <MapSizeSync center={center} />
                <TileLayer url={tileUrl} />
                {mapMode === 'hotspots'
                  ? (hotspots?.cells ?? []).map((cell, idx) => (
                      <CircleMarker
                        key={idx}
                        center={[cell.lat, cell.lng]}
                        radius={Math.min(24, 6 + cell.count * 2)}
                        pathOptions={{
                          color: cell.rising ? '#ef4444' : '#3b82f6',
                          fillOpacity: 0.45,
                        }}
                      >
                        <Popup>
                          Count: {cell.count} · Ratio: {cell.ratio}
                          {cell.rising ? ' (Rising)' : ''}
                        </Popup>
                      </CircleMarker>
                    ))
                  : (hotspots?.points ?? []).map((pt, idx) => (
                      <CircleMarker
                        key={idx}
                        center={[pt.lat, pt.lng]}
                        radius={5}
                        pathOptions={{ color: '#10b981', fillOpacity: 0.8 }}
                      >
                        <Popup>{pt.case_code ?? pt.category}</Popup>
                      </CircleMarker>
                    ))}
              </MapContainer>
            </div>
          </Card>
        </div>
      )}
    </div>
  )
}
