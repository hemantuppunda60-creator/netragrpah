import * as React from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Download,
  FileText,
  RefreshCw,
  Trash2,
  Upload,
  X,
} from 'lucide-react'
import { api } from '../../api/client'
import { useAuthStore } from '../../store/auth'
import { useToastStore } from '../../store/toast'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { Dialog } from '../../components/ui/Dialog'
import { Input } from '../../components/ui/Input'
import { Banner } from '../../components/common/Banner'
import { EmptyState } from '../../components/common/EmptyState'
import { ErrorState } from '../../components/common/ErrorState'
import { FileDropzone } from '../../components/common/FileDropzone'
import { KeyValueList } from '../../components/common/KeyValueList'
import { StatCard } from '../../components/common/StatCard'

interface CaseDetail {
  id: string
  case_code: string
  branch_id: string
  branch_name: string | null
  title: string
  description: string | null
  category: string | null
  status: string
  priority: string
  sharing_level: string
  fir_number: string | null
  occurred_at: string | null
  location_text: string | null
  analysis_state: string
  graph_version: number
  lead_officer_name: string | null
  created_at: string
  updated_at: string
  can_edit: boolean
  counts: { evidence: number; people: number; flags: number; predictions: number }
}

interface EvidenceItem {
  id: string
  case_id: string
  doc_type: string
  label: string | null
  original_filename: string
  mime_type: string
  size_bytes: number
  ingest_status: string
  ingest_error: string | null
  page_count: number | null
  extracted_chars: number | null
  row_count: number | null
  uploaded_by_name: string | null
  uploaded_at: string
}

interface EvidenceDetail extends EvidenceItem {
  raw_document?: {
    full_text?: string
    pages?: Array<{ page: number; text: string; ocr: boolean; ocr_confidence: number | null }>
    tables?: Array<{ sheet: string; columns: string[]; row_count: number }>
    warnings?: string[]
  } | null
  ingest_log?: Array<{
    name: string
    started_at: string
    finished_at: string
    ok: boolean
    detail: string
  }>
}

interface NoteItem {
  id: string
  author_name: string
  body: string
  created_at: string
}

const INGEST_VARIANT: Record<string, 'neutral' | 'accent' | 'success' | 'warning' | 'danger'> = {
  pending: 'neutral',
  processing: 'accent',
  done: 'success',
  failed: 'danger',
  skipped: 'warning',
}

function formatBytes(n: number) {
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  return `${(n / (1024 * 1024)).toFixed(1)} MB`
}

export function CaseWorkspacePage() {
  const { caseCode } = useParams<{ caseCode: string }>()
  const [searchParams, setSearchParams] = useSearchParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { permissions } = useAuthStore()
  const pushToast = useToastStore((s) => s.push)

  const activeTab = searchParams.get('tab') || 'overview'
  const showAddBanner = searchParams.get('banner') === 'add_evidence'

  const [uploadFiles, setUploadFiles] = React.useState<File[]>([])
  const [uploadDocType, setUploadDocType] = React.useState('complaint')
  const [pasteOpen, setPasteOpen] = React.useState(false)
  const [pasteTitle, setPasteTitle] = React.useState('')
  const [pasteText, setPasteText] = React.useState('')
  const [selectedEvidenceId, setSelectedEvidenceId] = React.useState<string | null>(null)
  const [drawerTab, setDrawerTab] = React.useState<'original' | 'extracted' | 'log'>('original')
  const [noteBody, setNoteBody] = React.useState('')
  const [confirmCloseStatus, setConfirmCloseStatus] = React.useState<string | null>(null)

  const decodedCode = caseCode ? decodeURIComponent(caseCode) : ''

  const caseQuery = useQuery({
    queryKey: ['case', decodedCode],
    queryFn: () => api.get<CaseDetail>(`/cases/${encodeURIComponent(decodedCode)}`),
    enabled: Boolean(decodedCode),
  })

  const c = caseQuery.data
  const caseId = c?.id ?? ''

  const evidenceQuery = useQuery({
    queryKey: ['evidence', caseId],
    queryFn: () => api.get<{ items: EvidenceItem[] }>(`/cases/${caseId}/evidence`),
    enabled: Boolean(caseId),
  })

  const notesQuery = useQuery({
    queryKey: ['case', caseId, 'notes'],
    queryFn: () => api.get<{ items: NoteItem[] }>(`/cases/${caseId}/notes`),
    enabled: Boolean(caseId),
  })

  const statusesQuery = useQuery({
    queryKey: ['config', 'options', 'case_status'],
    queryFn: () => api.get<{ items: Array<{ value: string; label: string }> }>('/config/options/case_status'),
  })

  const evidenceDetailQuery = useQuery({
    queryKey: ['evidence', 'detail', selectedEvidenceId],
    queryFn: () => api.get<EvidenceDetail>(`/evidence/${selectedEvidenceId}`),
    enabled: Boolean(selectedEvidenceId),
  })

  const statusMut = useMutation({
    mutationFn: (newStatus: string) =>
      api.post<CaseDetail>(`/cases/${caseId}/status`, { status: newStatus }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['case', decodedCode] })
      pushToast({ variant: 'success', title: 'Case status updated' })
      setConfirmCloseStatus(null)
    },
    onError: (err: unknown) => {
      pushToast({
        variant: 'danger',
        title: err instanceof Error ? err.message : 'Status update failed',
      })
    },
  })

  const uploadMut = useMutation({
    mutationFn: async (filesToUpload: File[]) => {
      const form = new FormData()
      filesToUpload.forEach((f) => form.append('files', f))
      form.append('doc_type', uploadDocType)
      return api.post<{ items: Array<{ id: string; filename: string }> }>(
        `/cases/${caseId}/evidence`,
        form,
      )
    },
    onSuccess: (res) => {
      setUploadFiles([])
      void queryClient.invalidateQueries({ queryKey: ['evidence', caseId] })
      void queryClient.invalidateQueries({ queryKey: ['case', decodedCode] })
      pushToast({ variant: 'success', title: `Uploaded ${res.items.length} file(s)` })
    },
    onError: (err: unknown) => {
      pushToast({ variant: 'danger', title: err instanceof Error ? err.message : 'Upload failed' })
    },
  })

  const pasteMut = useMutation({
    mutationFn: () =>
      api.post<{ items: Array<{ id: string }> }>(`/cases/${caseId}/evidence/paste`, {
        title: pasteTitle.trim() || 'Complaint text',
        text: pasteText,
        doc_type: 'complaint',
      }),
    onSuccess: () => {
      setPasteOpen(false)
      setPasteTitle('')
      setPasteText('')
      void queryClient.invalidateQueries({ queryKey: ['evidence', caseId] })
      void queryClient.invalidateQueries({ queryKey: ['case', decodedCode] })
      pushToast({ variant: 'success', title: 'Text added as evidence' })
    },
  })

  const reprocessMut = useMutation({
    mutationFn: (evId: string) => api.post(`/evidence/${evId}/reprocess`),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['evidence', caseId] })
      pushToast({ variant: 'info', title: 'Re-processing queued' })
    },
  })

  const deleteEvMut = useMutation({
    mutationFn: (evId: string) => api.delete(`/evidence/${evId}`),
    onSuccess: () => {
      if (selectedEvidenceId) setSelectedEvidenceId(null)
      void queryClient.invalidateQueries({ queryKey: ['evidence', caseId] })
      void queryClient.invalidateQueries({ queryKey: ['case', decodedCode] })
      pushToast({ variant: 'success', title: 'Evidence removed' })
    },
  })

  const noteMut = useMutation({
    mutationFn: () => api.post(`/cases/${caseId}/notes`, { body: noteBody }),
    onSuccess: () => {
      setNoteBody('')
      void queryClient.invalidateQueries({ queryKey: ['case', caseId, 'notes'] })
    },
  })

  if (caseQuery.isLoading) {
    return <div className="p-6 text-sm text-text-2">Loading case…</div>
  }

  if (caseQuery.isError || !c) {
    return (
      <ErrorState
        message={caseQuery.error instanceof Error ? caseQuery.error.message : 'Case not found'}
        onRetry={() => void caseQuery.refetch()}
      />
    )
  }

  const evidenceItems = evidenceQuery.data?.items ?? []
  const notes = notesQuery.data?.items ?? []
  const statusOpts = statusesQuery.data?.items ?? []
  const evDetail = evidenceDetailQuery.data

  const setTab = (tab: string) => {
    const next = new URLSearchParams(searchParams)
    next.set('tab', tab)
    setSearchParams(next, { replace: true })
  }

  return (
    <div className="space-y-4">
      {showAddBanner && (
        <Banner
          variant="info"
          title="Add evidence to begin analysis"
          description="Upload complaints, statements, call records, or bank statements in the Evidence tab."
        />
      )}

      {/* Sticky Workspace Header */}
      <div className="sticky top-0 z-10 rounded-md border border-border bg-surface p-4 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="space-y-1">
            <div className="flex items-center gap-2 text-xs text-text-3">
              <Link to="/cases" className="hover:underline">
                Cases
              </Link>
              <span>/</span>
              <span className="font-mono text-accent">{c.case_code}</span>
            </div>
            <h1 className="text-lg font-semibold text-text">{c.title}</h1>
            <div className="flex flex-wrap items-center gap-2 text-xs">
              {c.category && <Badge variant="neutral">{c.category}</Badge>}
              <Badge variant="neutral">{c.branch_name || 'Branch'}</Badge>
              <Badge variant="accent">Sharing: {c.sharing_level}</Badge>
              <Badge variant="neutral">Analysis: {c.analysis_state}</Badge>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {c.can_edit && (
              <select
                aria-label="Case status"
                value={c.status}
                onChange={(e) => {
                  const val = e.target.value
                  if (['closed', 'charge_sheeted', 'convicted', 'acquitted'].includes(val)) {
                    setConfirmCloseStatus(val)
                  } else {
                    statusMut.mutate(val)
                  }
                }}
                className="h-9 rounded-md border border-border bg-bg px-2.5 text-sm text-text"
              >
                {statusOpts.length === 0 ? (
                  <option value={c.status}>{c.status}</option>
                ) : (
                  statusOpts.map((o) => (
                    <option key={o.value} value={o.value}>
                      {o.label}
                    </option>
                  ))
                )}
              </select>
            )}
            {permissions.includes('evidence.upload') && c.can_edit && (
              <Button onClick={() => setTab('evidence')}>
                <Upload className="h-4 w-4" aria-hidden="true" />
                Add evidence
              </Button>
            )}
          </div>
        </div>

        <div className="mt-3 flex gap-4 border-t border-border pt-2.5 text-sm">
          {(['overview', 'evidence'] as const).map((t) => (
            <button
              key={t}
              type="button"
              onClick={() => setTab(t)}
              className={`pb-1 font-medium capitalize transition-colors ${
                activeTab === t
                  ? 'border-b-2 border-accent text-accent'
                  : 'text-text-2 hover:text-text'
              }`}
            >
              {t}
              {t === 'evidence' ? ` (${c.counts.evidence})` : ''}
            </button>
          ))}
        </div>
      </div>

      {activeTab === 'overview' && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          <div className="space-y-4 lg:col-span-2">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <StatCard title="People" value={c.counts.people} />
              <StatCard title="Evidence files" value={c.counts.evidence} />
              <StatCard title="Flags" value={c.counts.flags} />
              <StatCard title="Predictions" value={c.counts.predictions} />
            </div>

            <Card className="p-4 space-y-3">
              <h2 className="text-sm font-semibold text-text">Case notes</h2>
              {c.can_edit && (
                <form
                  onSubmit={(e) => {
                    e.preventDefault()
                    if (noteBody.trim()) noteMut.mutate()
                  }}
                  className="flex gap-2"
                >
                  <Input
                    value={noteBody}
                    onChange={(e) => setNoteBody(e.target.value)}
                    placeholder="Add an investigation note..."
                  />
                  <Button type="submit" disabled={noteMut.isPending}>
                    Add note
                  </Button>
                </form>
              )}
              {notes.length === 0 ? (
                <p className="text-sm text-text-3">No notes yet.</p>
              ) : (
                <div className="space-y-2">
                  {notes.map((n) => (
                    <div key={n.id} className="rounded border border-border bg-surface-2 p-2.5 text-sm">
                      <div className="flex justify-between text-xs text-text-3">
                        <span className="font-medium text-text-2">{n.author_name}</span>
                        <span>{new Date(n.created_at).toLocaleString()}</span>
                      </div>
                      <p className="mt-1 text-text">{n.body}</p>
                    </div>
                  ))}
                </div>
              )}
            </Card>
          </div>

          <Card className="p-4 space-y-3">
            <h2 className="text-sm font-semibold text-text">Case details</h2>
            <KeyValueList
              items={[
                { label: 'Case code', value: c.case_code },
                { label: 'FIR number', value: c.fir_number || '—' },
                { label: 'Priority', value: c.priority },
                { label: 'Location', value: c.location_text || '—' },
                { label: 'Lead officer', value: c.lead_officer_name || '—' },
                { label: 'Created', value: new Date(c.created_at).toLocaleString() },
              ]}
            />
            {c.description && (
              <div className="border-t border-border pt-2 text-sm text-text-2">
                {c.description}
              </div>
            )}
          </Card>
        </div>
      )}

      {activeTab === 'evidence' && (
        <div className="space-y-4">
          {permissions.includes('evidence.upload') && c.can_edit && (
            <Card className="p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <label className="text-xs font-medium text-text-2" htmlFor="ev-doctype">
                    Document kind
                  </label>
                  <select
                    id="ev-doctype"
                    value={uploadDocType}
                    onChange={(e) => setUploadDocType(e.target.value)}
                    className="h-8 rounded-md border border-border bg-bg px-2 text-xs text-text"
                  >
                    <option value="complaint">Complaint</option>
                    <option value="statement">Statement</option>
                    <option value="call_records">Call records</option>
                    <option value="bank_statement">Bank statement</option>
                    <option value="upi_statement">UPI statement</option>
                    <option value="image">Image</option>
                    <option value="other">Other</option>
                  </select>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <Button variant="secondary" size="sm" onClick={() => setPasteOpen(true)}>
                    Paste text
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => navigate(`/import?caseId=${c.id}&recordType=call_records`)}
                  >
                    Call records (CSV/XLSX)
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => navigate(`/import?caseId=${c.id}&recordType=transactions`)}
                  >
                    Bank transactions (CSV/XLSX)
                  </Button>
                </div>
              </div>

              <FileDropzone files={uploadFiles} onChange={setUploadFiles} />

              {uploadFiles.length > 0 && (
                <div className="flex justify-end">
                  <Button
                    onClick={() => uploadMut.mutate(uploadFiles)}
                    disabled={uploadMut.isPending}
                  >
                    {uploadMut.isPending ? 'Uploading…' : `Upload ${uploadFiles.length} file(s)`}
                  </Button>
                </div>
              )}
            </Card>
          )}

          {evidenceItems.length === 0 ? (
            <EmptyState
              icon={FileText}
              title="No evidence yet"
              description="Upload complaints, statements, call records or bank statements. The system reads them and builds the network."
            />
          ) : (
            <div className="overflow-x-auto rounded-md border border-border bg-surface">
              <table className="w-full border-collapse text-left text-sm">
                <thead>
                  <tr className="border-b border-border bg-surface-2 text-xs uppercase text-text-3">
                    <th className="px-3 py-2.5 font-medium">File</th>
                    <th className="px-3 py-2.5 font-medium">Kind</th>
                    <th className="px-3 py-2.5 font-medium">Uploaded by</th>
                    <th className="px-3 py-2.5 font-medium">Size</th>
                    <th className="px-3 py-2.5 font-medium">Status</th>
                    <th className="px-3 py-2.5 font-medium text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {evidenceItems.map((ev) => (
                    <tr
                      key={ev.id}
                      onClick={() => setSelectedEvidenceId(ev.id)}
                      className="cursor-pointer hover:bg-surface-2/60"
                    >
                      <td className="px-3 py-2.5 font-medium text-text">
                        {ev.original_filename}
                        {ev.ingest_error && (
                          <div className="text-xs font-normal text-danger">{ev.ingest_error}</div>
                        )}
                      </td>
                      <td className="px-3 py-2.5 text-text-2">{ev.doc_type}</td>
                      <td className="px-3 py-2.5 text-text-2">{ev.uploaded_by_name || '—'}</td>
                      <td className="px-3 py-2.5 text-text-2">{formatBytes(ev.size_bytes)}</td>
                      <td className="px-3 py-2.5">
                        <Badge variant={INGEST_VARIANT[ev.ingest_status] ?? 'neutral'}>
                          {ev.ingest_status}
                        </Badge>
                      </td>
                      <td
                        className="px-3 py-2.5 text-right"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <div className="inline-flex items-center gap-1">
                          <a
                            href={`/api/evidence/${ev.id}/download`}
                            target="_blank"
                            rel="noreferrer"
                            className="rounded p-1 text-text-2 hover:bg-surface-2"
                            title="Download original"
                          >
                            <Download className="h-4 w-4" />
                          </a>
                          {permissions.includes('evidence.upload') && c.can_edit && (
                            <button
                              type="button"
                              onClick={() => reprocessMut.mutate(ev.id)}
                              className="rounded p-1 text-text-2 hover:bg-surface-2"
                              title="Re-process"
                            >
                              <RefreshCw className="h-4 w-4" />
                            </button>
                          )}
                          {permissions.includes('evidence.delete') && c.can_edit && (
                            <button
                              type="button"
                              onClick={() => deleteEvMut.mutate(ev.id)}
                              className="rounded p-1 text-danger hover:bg-surface-2"
                              title="Remove evidence"
                            >
                              <Trash2 className="h-4 w-4" />
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* Paste Text Dialog */}
      <Dialog
        open={pasteOpen}
        onClose={() => setPasteOpen(false)}
        title="Paste complaint or statement text"
      >
        <form
          onSubmit={(e) => {
            e.preventDefault()
            pasteMut.mutate()
          }}
          className="space-y-3"
        >
          <div>
            <label className="mb-1 block text-xs font-medium text-text-2" htmlFor="paste-title">
              Title
            </label>
            <Input
              id="paste-title"
              value={pasteTitle}
              onChange={(e) => setPasteTitle(e.target.value)}
              placeholder="e.g. Complainant statement"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-text-2" htmlFor="paste-body">
              Text
            </label>
            <textarea
              id="paste-body"
              required
              rows={6}
              value={pasteText}
              onChange={(e) => setPasteText(e.target.value)}
              className="w-full rounded-md border border-border bg-bg p-2.5 text-sm text-text"
            />
          </div>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={() => setPasteOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={pasteMut.isPending}>
              {pasteMut.isPending ? 'Saving…' : 'Save text'}
            </Button>
          </div>
        </form>
      </Dialog>

      {/* Confirm Close Status Dialog */}
      <Dialog
        open={Boolean(confirmCloseStatus)}
        onClose={() => setConfirmCloseStatus(null)}
        title="Confirm closing case"
      >
        <p className="text-sm text-text-2">
          Are you sure you want to change the case status to <strong>{confirmCloseStatus}</strong>?
        </p>
        <div className="mt-4 flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setConfirmCloseStatus(null)}>
            Cancel
          </Button>
          <Button
            onClick={() => confirmCloseStatus && statusMut.mutate(confirmCloseStatus)}
            disabled={statusMut.isPending}
          >
            Confirm
          </Button>
        </div>
      </Dialog>

      {/* Evidence Drawer */}
      {selectedEvidenceId && (
        <div className="fixed inset-y-0 right-0 z-40 flex w-full max-w-[640px] flex-col border-l border-border bg-surface shadow-xl">
          <div className="flex items-center justify-between border-b border-border px-4 py-3">
            <div>
              <h3 className="text-sm font-semibold text-text">
                {evDetail?.original_filename || 'Evidence'}
              </h3>
              <p className="text-xs text-text-3">
                {evDetail?.doc_type} · {evDetail ? formatBytes(evDetail.size_bytes) : ''}
              </p>
            </div>
            <button
              type="button"
              onClick={() => setSelectedEvidenceId(null)}
              className="rounded p-1 text-text-2 hover:bg-surface-2"
              aria-label="Close evidence drawer"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          {evDetail?.ingest_status === 'failed' && (
            <div className="m-4">
              <Banner
                variant="danger"
                title="Ingestion failed"
                description={evDetail.ingest_error || 'File could not be parsed.'}
              />
            </div>
          )}

          <div className="flex gap-4 border-b border-border px-4 text-sm">
            {(['original', 'extracted', 'log'] as const).map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => setDrawerTab(t)}
                className={`py-2 capitalize ${
                  drawerTab === t
                    ? 'border-b-2 border-accent font-medium text-accent'
                    : 'text-text-2'
                }`}
              >
                {t}
              </button>
            ))}
          </div>

          <div className="flex-1 overflow-y-auto p-4 text-sm">
            {drawerTab === 'original' && (
              <pre className="whitespace-pre-wrap rounded border border-border bg-surface-2 p-3 font-mono text-xs text-text">
                {evDetail?.raw_document?.full_text || 'No extracted text available yet.'}
              </pre>
            )}
            {drawerTab === 'extracted' && (
              <p className="text-text-2">
                Entity and relation extraction appears here in Milestone 5.
              </p>
            )}
            {drawerTab === 'log' && (
              <div className="space-y-2">
                {(evDetail?.ingest_log ?? []).length === 0 ? (
                  <p className="text-text-3">No pipeline steps recorded yet.</p>
                ) : (
                  (evDetail?.ingest_log ?? []).map((step, i) => (
                    <div
                      key={`${step.name}-${i}`}
                      className="flex items-start justify-between rounded border border-border bg-surface-2 p-2.5 text-xs"
                    >
                      <div>
                        <span className="font-semibold text-text">{step.name}</span>
                        <div className="text-text-2">{step.detail}</div>
                      </div>
                      <Badge variant={step.ok ? 'success' : 'danger'}>
                        {step.ok ? 'ok' : 'error'}
                      </Badge>
                    </div>
                  ))
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
