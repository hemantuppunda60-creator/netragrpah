import * as React from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, Download } from 'lucide-react'
import { api, HttpError } from '../../api/client'
import { useAuthStore } from '../../store/auth'
import { PageHeader } from '../../components/layout/AppShell'
import { Card, CardHeader } from '../../components/ui/Card'
import { Button } from '../../components/ui/Button'
import { Select } from '../../components/ui/Select'
import { Input } from '../../components/ui/Input'
import { Badge } from '../../components/ui/Badge'
import { Stepper } from '../../components/common/Stepper'
import { FileDropzone } from '../../components/common/FileDropzone'
import { toast } from '../../store/toast'

interface RecordTypeInfo {
  record_type: string
  required: string[]
  fields: string[]
}

interface UploadResponse {
  id: string
  record_type: string
  filename: string
  total_rows: number
  columns: string[]
  sample_rows: Record<string, unknown>[]
  suggested_mapping: Record<string, string | null>
  confidence: Record<string, number>
}

interface ValidateResponse {
  total_rows: number
  ok_rows: number
  error_rows: number
  errors: { row: number; field: string; message: string }[]
  preview: Record<string, unknown>[]
}

interface RunResponse {
  id: string
  status: string
  ok_rows: number
  error_rows: number
}

const STEPS = [
  { key: 'upload', label: 'Choose type & file' },
  { key: 'map', label: 'Map columns' },
  { key: 'check', label: 'Check' },
  { key: 'run', label: 'Run' },
  { key: 'result', label: 'Result' },
]

export function ImportWizardPage() {
  const token = useAuthStore((s) => s.token)
  const queryClient = useQueryClient()
  const [searchParams] = useSearchParams()
  const boundCaseId = searchParams.get('caseId')
  const initialRecordType = searchParams.get('recordType') || 'persons'

  const [step, setStep] = React.useState(0)
  const [recordType, setRecordType] = React.useState(initialRecordType)
  const [files, setFiles] = React.useState<File[]>([])
  const [job, setJob] = React.useState<UploadResponse | null>(null)
  const [mapping, setMapping] = React.useState<Record<string, string | null>>({})
  const [templateName, setTemplateName] = React.useState('')
  const [validation, setValidation] = React.useState<ValidateResponse | null>(null)
  const [runResult, setRunResult] = React.useState<RunResponse | null>(null)

  const { data: recordTypes } = useQuery({
    queryKey: ['imports', 'record-types'],
    queryFn: () => api.get<RecordTypeInfo[]>('/imports/record-types'),
  })

  const { data: savedTemplates } = useQuery({
    queryKey: ['imports', 'templates', recordType],
    queryFn: () =>
      api.get<{ id: string; name: string; mapping: Record<string, string | null> }[]>(
        `/imports/templates?record_type=${recordType}`,
      ),
  })

  const currentTypeInfo = recordTypes?.find((r) => r.record_type === recordType)

  React.useEffect(() => {
    if (recordTypes && recordTypes.length > 0 && !recordTypes.some((r) => r.record_type === recordType)) {
      setRecordType(recordTypes[0].record_type)
    }
  }, [recordTypes, recordType])

  const uploadMutation = useMutation({
    mutationFn: async () => {
      const fd = new FormData()
      fd.append('file', files[0])
      fd.append('record_type', recordType)
      return api.post<UploadResponse>('/imports', fd)
    },
    onSuccess: (res) => {
      setJob(res)
      setMapping(res.suggested_mapping)
      setStep(1)
    },
    onError: (err) => {
      toast.error('Upload failed', err instanceof HttpError ? err.message : undefined)
    },
  })

  const validateMutation = useMutation({
    mutationFn: async () => {
      if (!job) throw new Error('No job')
      await api.put(`/imports/${job.id}/mapping`, {
        mapping,
        options: { update_existing: true, ...(boundCaseId ? { case_id: boundCaseId } : {}) },
        save_template_name: templateName.trim() || null,
      })
      return api.post<ValidateResponse>(`/imports/${job.id}/validate`)
    },
    onSuccess: (res) => {
      setValidation(res)
      setStep(2)
    },
    onError: (err) => {
      toast.error('Validation failed', err instanceof HttpError ? err.message : undefined)
    },
  })

  const runMutation = useMutation({
    mutationFn: () => {
      if (!job) throw new Error('No job')
      return api.post<RunResponse>(`/imports/${job.id}/run`, { confirm: true })
    },
    onSuccess: (res) => {
      setRunResult(res)
      setStep(4)
      void queryClient.invalidateQueries({ queryKey: ['persons'] })
      void queryClient.invalidateQueries({ queryKey: ['dashboard'] })
      toast.success('Import complete')
    },
    onError: (err) => {
      setStep(2)
      toast.error('Import failed', err instanceof HttpError ? err.message : undefined)
    },
  })

  const downloadFile = async (url: string, filename: string) => {
    const res = await fetch(url, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
    if (!res.ok) return
    const blob = await res.blob()
    const objUrl = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = objUrl
    a.download = filename
    a.click()
    URL.revokeObjectURL(objUrl)
  }

  return (
    <div>
      <PageHeader
        breadcrumb="Data"
        title="Import wizard"
        subtitle="Bulk import people, identifiers, or reference records with column mapping and idempotency."
      />

      <Stepper steps={STEPS} currentIndex={step} className="mb-6" />

      {step === 0 && (
        <Card className="space-y-4">
          <CardHeader
            title="1. Choose type and file"
            actions={
              <Button
                variant="secondary"
                size="sm"
                onClick={() =>
                  void downloadFile(
                    `/api/imports/templates/${recordType}/download`,
                    `${recordType}_template.csv`,
                  )
                }
              >
                <Download className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Download empty template</span>
              </Button>
            }
          />
          <div className="max-w-xs">
            <Select
              label="Record type"
              value={recordType}
              onChange={(e) => setRecordType(e.target.value)}
              options={(recordTypes ?? [{ record_type: 'persons' }]).map((rt) => ({
                value: rt.record_type,
                label: rt.record_type.replace('_', ' '),
              }))}
            />
          </div>
          <FileDropzone
            accept={['csv', 'xlsx', 'json']}
            multiple={false}
            files={files}
            onChange={setFiles}
          />
          <div className="flex justify-end">
            <Button
              disabled={files.length === 0}
              loading={uploadMutation.isPending}
              onClick={() => uploadMutation.mutate()}
            >
              Upload and map columns
            </Button>
          </div>
        </Card>
      )}

      {step === 1 && job && (
        <Card className="space-y-4">
          <CardHeader title={`2. Map columns (${job.filename} · ${job.total_rows} rows)`} />

          {savedTemplates && savedTemplates.length > 0 && (
            <div className="max-w-xs">
              <Select
                label="Use saved mapping"
                placeholder="Select a template…"
                options={savedTemplates.map((t) => ({ value: t.id, label: t.name }))}
                onChange={(e) => {
                  const tmpl = savedTemplates.find((t) => t.id === e.target.value)
                  if (tmpl) setMapping(tmpl.mapping)
                }}
              />
            </div>
          )}

          <div className="divide-y divide-border rounded-md border border-border">
            {job.columns.map((col) => (
              <div key={col} className="grid grid-cols-1 items-center gap-3 px-4 py-2.5 sm:grid-cols-2">
                <div>
                  <p className="font-mono text-xs text-text">{col}</p>
                  <p className="truncate text-2xs text-text-3">
                    Sample: {String(job.sample_rows[0]?.[col] ?? '—')}
                  </p>
                </div>
                <Select
                  aria-label={`Target field for ${col}`}
                  placeholder="Ignore column"
                  value={mapping[col] ?? ''}
                  onChange={(e) =>
                    setMapping((prev) => ({ ...prev, [col]: e.target.value || null }))
                  }
                  options={(currentTypeInfo?.fields ?? []).map((f) => ({
                    value: f,
                    label: currentTypeInfo?.required.includes(f) ? `${f} *` : f,
                  }))}
                />
              </div>
            ))}
          </div>

          <div className="max-w-sm">
            <Input
              label="Save this mapping as (optional)"
              placeholder="e.g. Station CSV format"
              value={templateName}
              onChange={(e) => setTemplateName(e.target.value)}
            />
          </div>

          <div className="flex justify-between">
            <Button variant="secondary" onClick={() => setStep(0)}>
              Back
            </Button>
            <Button loading={validateMutation.isPending} onClick={() => validateMutation.mutate()}>
              Validate rows
            </Button>
          </div>
        </Card>
      )}

      {step === 2 && validation && (
        <Card className="space-y-4">
          <CardHeader title="3. Validation summary" />
          <div className="flex flex-wrap gap-3">
            <Badge variant="neutral">Total: {validation.total_rows}</Badge>
            <Badge variant="success">Valid: {validation.ok_rows}</Badge>
            <Badge variant={validation.error_rows > 0 ? 'danger' : 'neutral'}>
              Errors: {validation.error_rows}
            </Badge>
          </div>

          {validation.errors.length > 0 && (
            <div className="max-h-48 overflow-y-auto rounded-sm border border-danger/30 bg-danger-soft/30 p-3 text-xs">
              {validation.errors.slice(0, 20).map((e, idx) => (
                <p key={idx} className="text-danger">
                  Row {e.row} ({e.field}): {e.message}
                </p>
              ))}
            </div>
          )}

          <div className="flex justify-between">
            <Button variant="secondary" onClick={() => setStep(1)}>
              Back to mapping
            </Button>
            <Button
              disabled={validation.ok_rows === 0}
              onClick={() => {
                setStep(3)
                runMutation.mutate()
              }}
            >
              Start import
            </Button>
          </div>
        </Card>
      )}

      {step === 3 && (
        <Card className="py-12 text-center">
          <p className="text-sm font-medium text-text">Importing records in batches of 500…</p>
        </Card>
      )}

      {step === 4 && runResult && (
        <Card className="space-y-4">
          <div className="flex items-center gap-2 text-success">
            <CheckCircle2 className="h-5 w-5" aria-hidden="true" />
            <h2 className="text-md font-semibold text-text">Import complete</h2>
          </div>
          <div className="flex flex-wrap gap-3">
            <Badge variant="success">Imported: {runResult.ok_rows}</Badge>
            <Badge variant={runResult.error_rows > 0 ? 'danger' : 'neutral'}>
              Failed rows: {runResult.error_rows}
            </Badge>
          </div>
          <div className="flex flex-wrap gap-3 pt-2">
            <Link
              to={
                recordType === 'org_units'
                  ? '/admin/org'
                  : recordType === 'users'
                    ? '/admin/users'
                    : '/registry'
              }
            >
              <Button>
                {recordType === 'org_units'
                  ? 'View organisation'
                  : recordType === 'users'
                    ? 'View users'
                    : 'View people in registry'}
              </Button>
            </Link>
            {runResult.error_rows > 0 && job && (
              <Button
                variant="secondary"
                onClick={() =>
                  void downloadFile(`/api/imports/${job.id}/errors.csv`, 'import_errors.csv')
                }
              >
                Download error rows CSV
              </Button>
            )}
          </div>
        </Card>
      )}
    </div>
  )
}
