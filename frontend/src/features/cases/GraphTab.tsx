import * as React from 'react'
import cytoscape from 'cytoscape'
import fcose from 'cytoscape-fcose'
import { useQuery } from '@tanstack/react-query'
import {
  Download,
  List,
  Maximize2,
  Network,
  RefreshCw,
  Search,
  X,
  ZoomIn,
  ZoomOut,
} from 'lucide-react'
import { api } from '../../api/client'
import { buildCytoscapeStyles } from '../../lib/graph-style'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { Input } from '../../components/ui/Input'
import { EmptyState } from '../../components/common/EmptyState'
import { ErrorState } from '../../components/common/ErrorState'
import { KeyValueList } from '../../components/common/KeyValueList'

cytoscape.use(fcose)

interface GraphNode {
  id: string
  key: string
  type: string
  name: string
  resolved: boolean
  person_id: string | null
  status: string | null
  attention: number
  community: number
  degree: number
  mentions: number
}

interface GraphEdge {
  id: string
  source: string
  target: string
  rel_type: string
  directed: boolean
  verified: boolean
  predicted: boolean
  weight: number
  amount_sum: number | null
  source_ref: string | null
}

interface GraphResponse {
  nodes: GraphNode[]
  edges: GraphEdge[]
  meta: {
    total_nodes: number
    total_edges: number
    returned_nodes: number
    truncated: boolean
    graph_version: number
    analysis_state: string
  }
}

interface DossierResponse {
  node: GraphNode
  person: {
    person_code: string
    full_name: string
    status: string
    masked?: boolean
    identifiers?: Array<{ kind: string; raw_value: string }>
  } | null
  mentions: Array<{ evidence_id: string; filename: string; page: number; sentence: string }>
  links: Array<{
    id: string
    rel_type: string
    other_key: string
    other_name: string
    other_type: string
    weight: number
  }>
  other_cases: {
    visible: Array<{ case_id: string; case_code: string; title: string }>
    restricted_count: number
  }
}

export function GraphTab({ caseId }: { caseId: string }) {
  const containerRef = React.useRef<HTMLDivElement>(null)
  const cyRef = React.useRef<cytoscape.Core | null>(null)

  const [viewMode, setViewMode] = React.useState<'graph' | 'list'>('graph')
  const [colourBy, setColourBy] = React.useState<'community' | 'type' | 'status'>('type')
  const [sizeBy, setSizeBy] = React.useState<'attention' | 'degree' | 'fixed'>('attention')
  const [layoutKind, setLayoutKind] = React.useState<'fcose' | 'circle' | 'breadthfirst'>('fcose')
  const [minStrength, setMinStrength] = React.useState(0)
  const [searchTerm, setSearchTerm] = React.useState('')
  const [selectedKey, setSelectedKey] = React.useState<string | null>(null)
  const [selectedEdge, setSelectedEdge] = React.useState<GraphEdge | null>(null)
  const [showLegend, setShowLegend] = React.useState(true)
  const [hiddenTypes, setHiddenTypes] = React.useState<Set<string>>(new Set())
  const [showPredicted, setShowPredicted] = React.useState(false)
  const [focusDepth, setFocusDepth] = React.useState<number | null>(null)
  const [pathTarget, setPathTarget] = React.useState<string>('')
  const [pathSummary, setPathSummary] = React.useState<string | null>(null)

  const graphQuery = useQuery({
    queryKey: ['graph', caseId, minStrength, showPredicted, focusDepth, selectedKey],
    queryFn: () => {
      const params = new URLSearchParams()
      params.set('min_weight', String(minStrength))
      params.set('verified', showPredicted ? 'all' : 'verified')
      if (focusDepth && selectedKey) {
        params.set('focus', selectedKey)
        params.set('depth', String(focusDepth))
      }
      return api.get<GraphResponse>(`/cases/${caseId}/graph?${params.toString()}`)
    },
    enabled: Boolean(caseId),
  })

  const dossierQuery = useQuery({
    queryKey: ['graph', caseId, 'node', selectedKey],
    queryFn: () =>
      api.get<DossierResponse>(
        `/cases/${caseId}/graph/nodes/${encodeURIComponent(selectedKey ?? '')}`,
      ),
    enabled: Boolean(caseId && selectedKey),
  })

  const nodes = React.useMemo(() => {
    const raw = graphQuery.data?.nodes ?? []
    if (hiddenTypes.size === 0) return raw
    return raw.filter((n) => !hiddenTypes.has(n.type))
  }, [graphQuery.data, hiddenTypes])

  const edges = React.useMemo(() => {
    const visibleKeys = new Set(nodes.map((n) => n.key))
    return (graphQuery.data?.edges ?? []).filter(
      (e) => visibleKeys.has(e.source) && visibleKeys.has(e.target),
    )
  }, [graphQuery.data, nodes])

  const runLayout = React.useCallback(
    (kind: 'fcose' | 'circle' | 'breadthfirst', incremental = false) => {
      const cy = cyRef.current
      if (!cy || cy.nodes().length === 0) return
      if (kind === 'circle') {
        cy.layout({ name: 'circle', animate: true, animationDuration: 350 }).run()
      } else if (kind === 'breadthfirst') {
        cy.layout({
          name: 'breadthfirst',
          roots: selectedKey ? [selectedKey] : undefined,
          animate: true,
          animationDuration: 350,
        }).run()
      } else {
        cy.layout({
          name: 'fcose',
          quality: 'default',
          randomize: !incremental,
          nodeSeparation: 90,
          animate: true,
          animationDuration: 400,
        } as cytoscape.LayoutOptions).run()
      }
    },
    [selectedKey],
  )

  const hasNodes = nodes.length > 0

  React.useEffect(() => {
    if (viewMode !== 'graph' || !containerRef.current || !hasNodes) return
    if (!cyRef.current) {
      try {
        cyRef.current = cytoscape({
          container: containerRef.current,
          elements: [],
          style: buildCytoscapeStyles(colourBy, sizeBy) as cytoscape.StylesheetStyle[],
          wheelSensitivity: 0.25,
        })
        cyRef.current.on('tap', 'node', (evt) => {
          setSelectedEdge(null)
          setSelectedKey(evt.target.id())
        })
        cyRef.current.on('tap', 'edge', (evt) => {
          setSelectedEdge(evt.target.data() as GraphEdge)
        })
        cyRef.current.on('tap', (evt) => {
          if (evt.target === cyRef.current) {
            setSelectedKey(null)
            setSelectedEdge(null)
          }
        })
      } catch {
        cyRef.current = null
      }
    }
    return () => {
      cyRef.current?.destroy()
      cyRef.current = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [viewMode, hasNodes])

  React.useEffect(() => {
    const cy = cyRef.current
    if (!cy) return
    cy.style(buildCytoscapeStyles(colourBy, sizeBy) as cytoscape.StylesheetStyle[])
  }, [colourBy, sizeBy])

  React.useEffect(() => {
    const cy = cyRef.current
    if (!cy || viewMode !== 'graph') return

    const existingIds = new Set(cy.nodes().map((n) => n.id()))
    const nextIds = new Set(nodes.map((n) => n.key))

    // Remove deleted nodes
    cy.nodes().forEach((n) => {
      if (!nextIds.has(n.id())) n.remove()
    })
    cy.edges().remove()

    const addedIds: string[] = []
    nodes.forEach((n) => {
      if (existingIds.has(n.key)) {
        cy.getElementById(n.key).data(n)
      } else {
        cy.add({ group: 'nodes', data: n, classes: existingIds.size > 0 ? 'new-halo' : '' })
        addedIds.push(n.key)
      }
    })
    edges.forEach((e) => {
      cy.add({ group: 'edges', data: e })
    })

    if (addedIds.length > 0) {
      runLayout(layoutKind, existingIds.size > 0)
      if (existingIds.size > 0) {
        window.setTimeout(() => {
          addedIds.forEach((id) => cy.getElementById(id).removeClass('new-halo'))
        }, 2000)
      }
    }
  }, [nodes, edges, viewMode, layoutKind, runLayout])

  const handleSearch = (q: string) => {
    setSearchTerm(q)
    const cy = cyRef.current
    if (!cy || !q.trim()) return
    const hit = nodes.find(
      (n) =>
        n.name.toLowerCase().includes(q.toLowerCase()) ||
        n.key.toLowerCase().includes(q.toLowerCase()),
    )
    if (hit) {
      const ele = cy.getElementById(hit.key)
      if (ele.length) {
        cy.animate({ center: { eles: ele }, zoom: 1.3 }, { duration: 250 })
        ele.select()
        setSelectedKey(hit.key)
      }
    }
  }

  const exportPng = () => {
    const cy = cyRef.current
    if (!cy) return
    const url = cy.png({ full: true, scale: 2 })
    const a = document.createElement('a')
    a.href = url
    a.download = `case-${caseId}-graph.png`
    a.click()
  }

  if (graphQuery.isError) {
    return (
      <ErrorState
        message={graphQuery.error instanceof Error ? graphQuery.error.message : 'Failed to load graph'}
        onRetry={() => void graphQuery.refetch()}
      />
    )
  }

  if (!graphQuery.isLoading && (graphQuery.data?.nodes.length ?? 0) === 0) {
    return (
      <EmptyState
        icon={Network}
        title="No network yet"
        description="Upload evidence to see people and connections."
      />
    )
  }

  const allTypes = Array.from(new Set((graphQuery.data?.nodes ?? []).map((n) => n.type)))
  const dossier = dossierQuery.data

  return (
    <div className="space-y-3">
      {/* 48px Toolbar */}
      <div className="flex flex-wrap items-center gap-2 rounded-md border border-border bg-surface px-3 py-2">
        <div className="relative w-52">
          <Search
            className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-text-3"
            aria-hidden="true"
          />
          <Input
            value={searchTerm}
            onChange={(e) => handleSearch(e.target.value)}
            placeholder="Find node…"
            className="h-8 pl-8 text-xs"
            aria-label="Search graph nodes"
          />
        </div>

        <select
          aria-label="Colour by"
          value={colourBy}
          onChange={(e) => setColourBy(e.target.value as 'community' | 'type' | 'status')}
          className="h-8 rounded border border-border bg-bg px-2 text-xs text-text"
        >
          <option value="community">Colour: Community</option>
          <option value="type">Colour: Type</option>
          <option value="status">Colour: Status</option>
        </select>

        <select
          aria-label="Size by"
          value={sizeBy}
          onChange={(e) => setSizeBy(e.target.value as 'attention' | 'degree' | 'fixed')}
          className="h-8 rounded border border-border bg-bg px-2 text-xs text-text"
        >
          <option value="attention">Size: Attention</option>
          <option value="degree">Size: Connections</option>
          <option value="fixed">Size: Same</option>
        </select>

        <select
          aria-label="Graph layout"
          value={layoutKind}
          onChange={(e) => {
            const next = e.target.value as 'fcose' | 'circle' | 'breadthfirst'
            setLayoutKind(next)
            runLayout(next)
          }}
          className="h-8 rounded border border-border bg-bg px-2 text-xs text-text"
        >
          <option value="fcose">Layout: Auto</option>
          <option value="circle">Layout: Circle</option>
          <option value="breadthfirst">Layout: Tree</option>
        </select>

        <label className="flex items-center gap-1.5 text-xs text-text-2">
          Min strength
          <input
            type="range"
            min={0}
            max={10}
            value={minStrength}
            onChange={(e) => setMinStrength(Number(e.target.value))}
            className="w-20"
          />
          <span className="font-mono">{minStrength}</span>
        </label>

        <button
          type="button"
          onClick={() => setShowPredicted(!showPredicted)}
          className={`h-8 rounded border px-2.5 text-xs font-medium ${
            showPredicted
              ? 'border-accent bg-accent-soft text-accent'
              : 'border-border bg-bg text-text-2'
          }`}
        >
          Predicted
        </button>

        {selectedKey && (
          <div className="flex items-center gap-1">
            <select
              aria-label="Focus depth"
              value={focusDepth ?? ''}
              onChange={(e) => setFocusDepth(e.target.value ? Number(e.target.value) : null)}
              className="h-8 rounded border border-border bg-bg px-2 text-xs text-text"
            >
              <option value="">Focus: Off</option>
              <option value="1">Depth 1</option>
              <option value="2">Depth 2</option>
              <option value="3">Depth 3</option>
            </select>
            <select
              aria-label="Path to node"
              value={pathTarget}
              onChange={async (e) => {
                const dst = e.target.value
                setPathTarget(dst)
                if (!dst || !selectedKey) {
                  setPathSummary(null)
                  return
                }
                const res = await api.get<{
                  path: { nodes: Array<{ key: string; name: string }> } | null
                }>(
                  `/cases/${caseId}/graph/path?from=${encodeURIComponent(selectedKey)}&to=${encodeURIComponent(dst)}`,
                )
                setPathSummary(
                  res.path
                    ? `Path: ${res.path.nodes.map((n) => n.name || n.key).join(' → ')}`
                    : 'No path within 6 hops',
                )
              }}
              className="h-8 max-w-[140px] rounded border border-border bg-bg px-2 text-xs text-text"
            >
              <option value="">Path to…</option>
              {nodes
                .filter((n) => n.key !== selectedKey)
                .map((n) => (
                  <option key={n.key} value={n.key}>
                    {n.name}
                  </option>
                ))}
            </select>
          </div>
        )}

        <div className="ml-auto flex items-center gap-1">
          <Button
            size="sm"
            variant="secondary"
            onClick={() => cyRef.current?.zoom(cyRef.current.zoom() * 1.2)}
            aria-label="Zoom in"
          >
            <ZoomIn className="h-3.5 w-3.5" />
          </Button>
          <Button
            size="sm"
            variant="secondary"
            onClick={() => cyRef.current?.zoom(cyRef.current.zoom() * 0.8)}
            aria-label="Zoom out"
          >
            <ZoomOut className="h-3.5 w-3.5" />
          </Button>
          <Button
            size="sm"
            variant="secondary"
            onClick={() => cyRef.current?.fit()}
            aria-label="Fit graph"
          >
            <Maximize2 className="h-3.5 w-3.5" />
          </Button>
          <Button
            size="sm"
            variant="secondary"
            onClick={() => runLayout(layoutKind)}
            aria-label="Re-layout"
          >
            <RefreshCw className="h-3.5 w-3.5" />
          </Button>
          <Button size="sm" variant="secondary" onClick={exportPng} aria-label="Export PNG">
            <Download className="h-3.5 w-3.5" />
          </Button>
          <Button
            size="sm"
            variant="secondary"
            onClick={() => setViewMode(viewMode === 'graph' ? 'list' : 'graph')}
          >
            {viewMode === 'graph' ? (
              <>
                <List className="h-3.5 w-3.5" /> List
              </>
            ) : (
              <>
                <Network className="h-3.5 w-3.5" /> Graph
              </>
            )}
          </Button>
        </div>
      </div>

      {/* Node type filter chips */}
      {pathSummary && (
        <div className="rounded border border-accent/30 bg-accent-soft px-3 py-1.5 text-xs text-text">
          {pathSummary}
        </div>
      )}
      <div className="flex flex-wrap items-center gap-1.5 text-xs">
        {allTypes.map((t) => {
          const active = !hiddenTypes.has(t)
          return (
            <button
              key={t}
              type="button"
              onClick={() => {
                const next = new Set(hiddenTypes)
                if (active) next.add(t)
                else next.delete(t)
                setHiddenTypes(next)
              }}
              className={`rounded-pill border px-2.5 py-0.5 ${
                active
                  ? 'border-accent bg-accent-soft text-accent'
                  : 'border-border bg-surface text-text-3'
              }`}
            >
              {t}
            </button>
          )
        })}
      </div>

      <div className="relative flex gap-3">
        {viewMode === 'graph' ? (
          <div className="relative min-h-[520px] h-[68vh] flex-1 rounded-md border border-border bg-surface">
            <div ref={containerRef} className="h-full w-full" />

            {/* Collapsible Legend */}
            <div className="absolute bottom-3 left-3 rounded border border-border bg-surface/95 p-2 text-xs shadow-sm">
              <button
                type="button"
                onClick={() => setShowLegend(!showLegend)}
                className="font-medium text-text-2 hover:text-text"
              >
                {showLegend ? 'Hide legend' : 'Legend'}
              </button>
              {showLegend && (
                <div className="mt-2 space-y-1.5 text-text-2">
                  <div className="flex items-center gap-2">
                    <span className="inline-block h-2.5 w-2.5 rounded-full bg-[#EF4444]" />
                    <span>Suspect / High-risk person</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="inline-block h-2.5 w-2.5 rounded-full bg-[#22C55E]" />
                    <span>Person / Witness (normal)</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="inline-block h-2.5 w-2.5 rounded-full bg-[#38BDF8]" />
                    <span>Phone</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="inline-block h-2.5 w-2.5 rounded-full bg-[#F59E0B]" />
                    <span>Bank account</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="inline-block h-2.5 w-2.5 rounded-full bg-[#A855F7]" />
                    <span>Vehicle</span>
                  </div>
                  <div className="border-t border-border pt-1 text-2xs text-text-3">
                    Lines: <span className="text-[#38BDF8]">called</span> · <span className="text-[#F59E0B]">money</span> · <span className="text-[#2563EB]">dashed = predicted</span>
                  </div>
                </div>
              )}
            </div>

            {/* Edge Popover */}
            {selectedEdge && (
              <div className="absolute right-3 top-3 w-72 rounded-md border border-border bg-surface p-3 text-xs shadow-lg">
                <div className="flex items-center justify-between font-semibold text-text">
                  <span>{selectedEdge.rel_type}</span>
                  <button type="button" onClick={() => setSelectedEdge(null)}>
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>
                <div className="mt-1 space-y-1 text-text-2">
                  <div>
                    {selectedEdge.source} → {selectedEdge.target}
                  </div>
                  <div>Weight: {selectedEdge.weight}</div>
                  {selectedEdge.amount_sum != null && (
                    <div>Amount: Rs {selectedEdge.amount_sum.toLocaleString()}</div>
                  )}
                  {selectedEdge.source_ref && <div>Source: {selectedEdge.source_ref}</div>}
                </div>
              </div>
            )}
          </div>
        ) : (
          <div className="flex-1 overflow-x-auto rounded-md border border-border bg-surface">
            <table className="w-full border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-border bg-surface-2 text-xs uppercase text-text-3">
                  <th className="px-3 py-2">Key</th>
                  <th className="px-3 py-2">Name</th>
                  <th className="px-3 py-2">Type</th>
                  <th className="px-3 py-2">Mentions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {nodes.map((n) => (
                  <tr
                    key={n.key}
                    onClick={() => setSelectedKey(n.key)}
                    className="cursor-pointer hover:bg-surface-2"
                  >
                    <td className="px-3 py-2 font-mono text-xs">{n.key}</td>
                    <td className="px-3 py-2 font-medium">{n.name}</td>
                    <td className="px-3 py-2">
                      <Badge variant="neutral">{n.type}</Badge>
                    </td>
                    <td className="px-3 py-2">{n.mentions}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {/* 440px Dossier Drawer */}
        {selectedKey && (
          <div className="w-[440px] shrink-0 rounded-md border border-border bg-surface p-4 text-sm shadow-sm overflow-y-auto max-h-[68vh]">
            <div className="flex items-start justify-between border-b border-border pb-2">
              <div>
                <h3 className="font-semibold text-text">{dossier?.node.name || selectedKey}</h3>
                <div className="mt-1 flex items-center gap-2">
                  <Badge variant="neutral">{dossier?.node.type || 'Entity'}</Badge>
                  {dossier?.node.resolved === false && (
                    <Badge variant="warning">Unresolved</Badge>
                  )}
                </div>
              </div>
              <button
                type="button"
                onClick={() => setSelectedKey(null)}
                aria-label="Close dossier"
                className="rounded p-1 text-text-3 hover:bg-surface-2"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {dossier && (
              <div className="mt-3 space-y-4">
                <KeyValueList
                  items={[
                    { label: 'Key', value: dossier.node.key },
                    { label: 'Mentions', value: String(dossier.node.mentions) },
                    { label: 'Attention', value: dossier.node.attention.toFixed(2) },
                  ]}
                />

                {dossier.other_cases.visible.length + dossier.other_cases.restricted_count > 0 && (
                  <div className="rounded border border-border bg-surface-2 p-2.5 text-xs">
                    <div className="font-semibold text-text">Cross-case</div>
                    {dossier.other_cases.visible.length > 0 && (
                      <div className="mt-1 text-text-2">
                        Appears in {dossier.other_cases.visible.length} other accessible case(s)
                      </div>
                    )}
                    {dossier.other_cases.restricted_count > 0 && (
                      <div className="mt-0.5 text-text-3">
                        Also seen in {dossier.other_cases.restricted_count} restricted branch case(s)
                      </div>
                    )}
                  </div>
                )}

                <div>
                  <h4 className="mb-1 text-xs font-semibold uppercase text-text-3">
                    Connections ({dossier.links.length})
                  </h4>
                  <div className="space-y-1">
                    {dossier.links.map((lk) => (
                      <button
                        key={lk.id}
                        type="button"
                        onClick={() => setSelectedKey(lk.other_key)}
                        className="flex w-full items-center justify-between rounded border border-border px-2.5 py-1.5 text-left text-xs hover:bg-surface-2"
                      >
                        <span>
                          <span className="font-medium text-text">{lk.other_name}</span>{' '}
                          <span className="text-text-3">({lk.rel_type})</span>
                        </span>
                        <span className="font-mono text-text-3">{lk.weight}</span>
                      </button>
                    ))}
                  </div>
                </div>

                {dossier.mentions.length > 0 && (
                  <div>
                    <h4 className="mb-1 text-xs font-semibold uppercase text-text-3">
                      Evidence mentions
                    </h4>
                    <div className="space-y-1.5">
                      {dossier.mentions.slice(0, 6).map((m, idx) => (
                        <div key={idx} className="rounded bg-surface-2 p-2 text-xs text-text-2">
                          <div className="font-medium text-text">
                            {m.filename} (p. {m.page})
                          </div>
                          <div className="mt-0.5">{m.sentence}</div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
