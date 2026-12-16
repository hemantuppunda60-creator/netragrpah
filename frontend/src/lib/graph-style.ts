/** Cytoscape visual language (spec §13.4). */

export const COMMUNITY_PALETTE = [
  '#4E79A7',
  '#F28E2B',
  '#E15759',
  '#76B7B2',
  '#59A14F',
  '#EDC948',
  '#B07AA1',
  '#FF9DA7',
  '#9C755F',
  '#8CD17D',
]

export const NODE_SHAPES: Record<string, string> = {
  Person: 'ellipse',
  Phone: 'round-rectangle',
  BankAccount: 'diamond',
  Vehicle: 'hexagon',
  Email: 'rectangle',
  Location: 'round-tag',
  Organization: 'barrel',
}

export const TYPE_COLORS: Record<string, string> = {
  Person: '#22C55E',
  Phone: '#38BDF8',
  BankAccount: '#F59E0B',
  Vehicle: '#A855F7',
  Email: '#EC4899',
  Location: '#14B8A6',
  Organization: '#9C755F',
}

export const STATUS_BORDER_COLORS: Record<string, string> = {
  recorded: '#667085',
  suspect: '#D97706',
  accused: '#DC2626',
  convicted: '#912018',
}

export function communityColor(community: number): string {
  if (community < 0) return '#98A2B3'
  return COMMUNITY_PALETTE[Math.abs(community) % COMMUNITY_PALETTE.length]
}

export function truncateLabel(label: string, max = 22): string {
  if (!label) return ''
  return label.length > max ? `${label.slice(0, max - 1)}…` : label
}

export function formatIndianShort(amount: number): string {
  if (amount >= 10_000_000) return `Rs ${(amount / 10_000_000).toFixed(1)}Cr`
  if (amount >= 100_000) return `Rs ${(amount / 100_000).toFixed(1)}L`
  if (amount >= 1_000) return `Rs ${(amount / 1_000).toFixed(1)}K`
  return `Rs ${Math.round(amount)}`
}

export function buildCytoscapeStyles(colourBy: 'community' | 'type' | 'status', sizeBy: 'attention' | 'degree' | 'fixed') {
  return [
    {
      selector: 'node',
      style: {
        shape: (ele: { data: (k: string) => string }) => NODE_SHAPES[ele.data('type')] ?? 'ellipse',
        'background-color': (ele: { data: (k: string) => unknown }) => {
          const typ = String(ele.data('type') ?? '')
          const status = String(ele.data('status') || 'recorded').toLowerCase()
          const att = Number(ele.data('attention') ?? 0)
          if (colourBy === 'type') {
            if (typ === 'Person' && (status === 'suspect' || status === 'accused' || status === 'convicted' || att >= 0.4)) {
              return '#EF4444'
            }
            return TYPE_COLORS[typ] ?? '#98A2B3'
          }
          if (colourBy === 'status') {
            if (status === 'suspect' || status === 'accused' || status === 'convicted') return '#EF4444'
            return '#22C55E'
          }
          return communityColor(Number(ele.data('community') ?? -1))
        },
        width: (ele: { data: (k: string) => unknown }) => {
          if (sizeBy === 'fixed') return 28
          if (sizeBy === 'degree') return Math.min(64, 24 + Number(ele.data('degree') ?? 0) * 4)
          const att = Number(ele.data('attention') ?? 0)
          return att > 0 ? Math.min(64, 24 + 40 * att) : 28
        },
        height: (ele: { data: (k: string) => unknown }) => {
          if (sizeBy === 'fixed') return 28
          if (sizeBy === 'degree') return Math.min(64, 24 + Number(ele.data('degree') ?? 0) * 4)
          const att = Number(ele.data('attention') ?? 0)
          return att > 0 ? Math.min(64, 24 + 40 * att) : 28
        },
        'border-width': (ele: { data: (k: string) => unknown }) =>
          ele.data('type') === 'Person' ? 3 : 1.5,
        'border-color': (ele: { data: (k: string) => unknown }) => {
          if (ele.data('type') === 'Person') {
            return STATUS_BORDER_COLORS[String(ele.data('status') || 'recorded')] ?? '#667085'
          }
          return '#667085'
        },
        'border-style': (ele: { data: (k: string) => unknown }) =>
          ele.data('resolved') === false ? 'dashed' : 'solid',
        label: (ele: { data: (k: string) => unknown }) =>
          truncateLabel(String(ele.data('name') || ele.data('key') || '')),
        'font-size': 11,
        'min-zoomed-font-size': 9,
        'text-valign': 'bottom',
        'text-margin-y': 5,
        color: '#E2E8F0',
        'text-outline-width': 2,
        'text-outline-color': '#0F172A',
        'text-background-color': '#0F172A',
        'text-background-opacity': 0.85,
        'text-background-padding': 2,
      },
    },
    {
      selector: 'node[attention >= 0.35], node[status = "suspect"], node[status = "accused"], node:selected, node.highlighted',
      style: {
        'min-zoomed-font-size': 0,
        'z-index': 10,
      },
    },
    {
      selector: 'node.new-halo',
      style: {
        'underlay-color': '#2563EB',
        'underlay-opacity': 0.25,
        'underlay-padding': 8,
      },
    },
    {
      selector: 'node:selected',
      style: {
        'border-width': 3,
        'border-color': '#2563EB',
      },
    },
    {
      selector: 'node.dimmed, edge.dimmed',
      style: {
        opacity: 0.15,
      },
    },
    {
      selector: 'edge',
      style: {
        width: (ele: { data: (k: string) => unknown }) =>
          Math.min(6, 1.5 + Math.log2(Math.max(1, Number(ele.data('weight') ?? 1)))),
        'line-color': '#64748B',
        'target-arrow-color': '#64748B',
        'target-arrow-shape': (ele: { data: (k: string) => unknown }) =>
          ele.data('directed') ? 'triangle' : 'none',
        'curve-style': 'bezier',
        opacity: 0.55,
        label: '',
        'font-size': 9,
        color: '#E2E8F0',
        'text-background-color': '#0F172A',
        'text-background-opacity': 0.85,
        'text-background-padding': 2,
      },
    },
    {
      selector: 'edge:selected, edge.highlighted',
      style: {
        opacity: 0.95,
        'z-index': 10,
        label: (ele: { data: (k: string) => unknown }) => {
          const rel = String(ele.data('rel_type') ?? '')
          if (rel === 'transferred_money') {
            const amt = Number(ele.data('amount_sum') ?? 0)
            return amt > 0 ? formatIndianShort(amt) : 'money'
          }
          return rel.replace(/_/g, ' ')
        },
      },
    },
    {
      selector: 'edge[rel_type = "called"]',
      style: {
        'line-color': '#38BDF8',
        'target-arrow-color': '#38BDF8',
      },
    },
    {
      selector: 'edge[rel_type = "transferred_money"]',
      style: {
        'line-color': '#F59E0B',
        'target-arrow-color': '#F59E0B',
      },
    },
    {
      selector: 'edge[?predicted]',
      style: {
        'line-style': 'dashed',
        'line-color': '#2563EB',
        'target-arrow-color': '#2563EB',
        width: 2,
      },
    },
  ]
}
