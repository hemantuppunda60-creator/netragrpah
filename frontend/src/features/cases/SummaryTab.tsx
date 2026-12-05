import * as React from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Download, FileText, RefreshCw } from 'lucide-react'
import { api } from '../../api/client'
import { Card } from '../../components/ui/Card'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { Banner } from '../../components/common/Banner'
import { useToastStore } from '../../store/toast'

interface Citation {
  type: string
  id: string
  label: string
  page?: number
}

interface SummarySection {
  title: string
  items: Array<{ text: string; citations: Citation[] }>
}

interface SummaryResponse {
  generated_with: 'template' | 'llm'
  generated_at: string
  case_updated_at: string | null
  sections: SummarySection[]
  disclaimer: string
}

interface ReportItem {
  id: string
  kind: string
  params: { sha256?: string; generated_with?: string }
  generated_at: string
}

export function SummaryTab({
  caseId,
  caseUpdatedAt,
}: {
  caseId: string
  caseUpdatedAt?: string
}) {
  const qc = useQueryClient()
  const pushToast = useToastStore((s) => s.push)
  const [summary, setSummary] = React.useState<SummaryResponse | null>(null)

  const genMut = useMutation({
    mutationFn: (mode: 'auto' | 'template' = 'auto') =>
      api.post<SummaryResponse>(`/cases/${caseId}/summary`, { mode }),
    onSuccess: (data) => setSummary(data),
  })

  React.useEffect(() => {
    if (caseId) {
      genMut.mutate('auto')
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [caseId])

  const reportsQ = useQuery({
    queryKey: ['case', caseId, 'reports'],
    queryFn: () => api.get<{ items: ReportItem[] }>(`/cases/${caseId}/reports`),
    enabled: Boolean(caseId),
  })

  const exportMut = useMutation({
    mutationFn: () =>
      api.post<{ id: string }>(`/cases/${caseId}/reports`, {
        include: ['summary', 'people', 'flags', 'evidence_list'],
      }),
    onSuccess: () => {
      pushToast({ title: 'PDF report generated', variant: 'success' })
      void qc.invalidateQueries({ queryKey: ['case', caseId, 'reports'] })
    },
  })

  const isStale =
    summary && caseUpdatedAt
      ? new Date(caseUpdatedAt).getTime() > new Date(summary.generated_at).getTime()
      : false

  return (
    <div className="space-y-4">
      <Card className="p-4 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-sm font-semibold text-text">Case Summary</h2>
          {summary && (
            <Badge variant={summary.generated_with === 'llm' ? 'accent' : 'neutral'}>
              {summary.generated_with === 'llm' ? 'AI-assisted' : 'Generated from rules'}
            </Badge>
          )}
          {summary && (
            <span className="text-xs text-text-3">
              Generated {new Date(summary.generated_at).toLocaleString()}
            </span>
          )}
        </div>
        <div className="flex items-center gap-2">
          <Button
            size="sm"
            variant="secondary"
            disabled={genMut.isPending}
            onClick={() => genMut.mutate('auto')}
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Regenerate</span>
          </Button>
          <Button
            size="sm"
            disabled={exportMut.isPending}
            onClick={() => exportMut.mutate()}
          >
            <FileText className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Export PDF</span>
          </Button>
        </div>
      </Card>

      {isStale && (
        <Banner
          variant="warning"
          title="The case changed after this summary was created"
          action={
            <Button size="sm" variant="secondary" onClick={() => genMut.mutate('auto')}>
              Regenerate
            </Button>
          }
        />
      )}

      {genMut.isPending && !summary ? (
        <Card className="p-6 text-sm text-text-2">Generating summary…</Card>
      ) : summary ? (
        <div className="space-y-3">
          {summary.sections.map((sec) => (
            <Card key={sec.title} className="p-4 space-y-2">
              <h3 className="text-sm font-semibold text-text">{sec.title}</h3>
              <ul className="space-y-2 text-xs text-text">
                {sec.items.map((item, idx) => (
                  <li key={idx} className="space-y-1">
                    <p>{item.text}</p>
                    {item.citations.length > 0 && (
                      <div className="flex flex-wrap gap-1">
                        {item.citations.map((c, ci) => (
                          <Badge key={`${c.id}-${ci}`} variant="neutral">
                            {c.label}
                          </Badge>
                        ))}
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            </Card>
          ))}
          <p className="text-xs text-text-3">{summary.disclaimer}</p>
        </div>
      ) : null}

      <Card className="p-4 space-y-2">
        <h3 className="text-sm font-semibold text-text">Exported PDF Reports</h3>
        {(reportsQ.data?.items ?? []).length === 0 ? (
          <p className="text-xs text-text-3">No PDF reports exported yet.</p>
        ) : (
          <div className="divide-y divide-border text-xs">
            {(reportsQ.data?.items ?? []).map((rep) => (
              <div key={rep.id} className="flex items-center justify-between py-2">
                <div>
                  <span className="font-mono text-text">{rep.id.slice(0, 8)}</span>
                  <span className="ml-2 text-text-3">
                    {new Date(rep.generated_at).toLocaleString()}
                  </span>
                </div>
                <a
                  href={`/api/reports/${rep.id}/download`}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 font-medium text-accent hover:underline"
                >
                  <Download className="h-3.5 w-3.5" aria-hidden="true" />
                  Download PDF
                </a>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  )
}
