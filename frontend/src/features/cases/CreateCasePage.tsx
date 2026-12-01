import * as React from 'react'
import { useNavigate } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import { api } from '../../api/client'
import { useAuthStore } from '../../store/auth'
import { useToastStore } from '../../store/toast'
import { Button } from '../../components/ui/Button'
import { Input } from '../../components/ui/Input'
import { Card } from '../../components/ui/Card'

interface OptionItem {
  value: string
  label: string
  is_active?: boolean
}

interface CustomFieldDef {
  key: string
  label: string
  field_type: string
  required?: boolean
  options?: string[]
}

export function CreateCasePage() {
  const navigate = useNavigate()
  const { user } = useAuthStore()
  const pushToast = useToastStore((s) => s.push)

  const [title, setTitle] = React.useState('')
  const [category, setCategory] = React.useState('')
  const [status, setStatus] = React.useState('open')
  const [priority, setPriority] = React.useState('medium')
  const [sharingLevel, setSharingLevel] = React.useState('branch')
  const [firNumber, setFirNumber] = React.useState('')
  const [occurredAt, setOccurredAt] = React.useState('')
  const [locationText, setLocationText] = React.useState('')
  const [description, setDescription] = React.useState('')
  const [attributes, setAttributes] = React.useState<Record<string, string>>({})

  const statusesQuery = useQuery({
    queryKey: ['config', 'options', 'case_status'],
    queryFn: () => api.get<{ items: OptionItem[] }>('/config/options/case_status'),
  })
  const categoriesQuery = useQuery({
    queryKey: ['config', 'options', 'crime_category'],
    queryFn: () => api.get<{ items: OptionItem[] }>('/config/options/crime_category'),
  })
  const customFieldsQuery = useQuery({
    queryKey: ['config', 'custom-fields', 'case'],
    queryFn: () => api.get<{ items: CustomFieldDef[] }>('/config/custom-fields?entity=case'),
  })

  const createMut = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      api.post<{ id: string; case_code: string }>('/cases', body),
    onSuccess: (created) => {
      pushToast({ variant: 'success', title: `Case ${created.case_code} created` })
      navigate(`/cases/${encodeURIComponent(created.case_code)}?banner=add_evidence`)
    },
    onError: (err: unknown) => {
      pushToast({
        variant: 'danger',
        title: err instanceof Error ? err.message : 'Failed to create case',
      })
    },
  })

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    if (!title.trim()) return
    createMut.mutate({
      title: title.trim(),
      category: category || null,
      status,
      priority,
      sharing_level: sharingLevel,
      branch_id: user?.branch?.id || null,
      fir_number: firNumber.trim() || null,
      occurred_at: occurredAt ? new Date(occurredAt).toISOString() : null,
      location_text: locationText.trim() || null,
      description: description.trim() || null,
      attributes,
    })
  }

  const statusOpts = (statusesQuery.data?.items ?? []).filter((o) => o.is_active !== false)
  const categoryOpts = (categoriesQuery.data?.items ?? []).filter((o) => o.is_active !== false)
  const customFields = customFieldsQuery.data?.items ?? []

  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <div>
        <h1 className="text-xl font-semibold text-text">New case</h1>
        <p className="text-sm text-text-2">Create an investigation case to start collecting evidence</p>
      </div>

      <Card className="p-5">
        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="mb-1 block text-xs font-medium text-text-2" htmlFor="case-title">
              Title *
            </label>
            <Input
              id="case-title"
              required
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g. Metro Jewellery Theft Ring"
            />
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-text-2" htmlFor="case-cat">
                Crime type
              </label>
              <select
                id="case-cat"
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                className="h-9 w-full rounded-md border border-border bg-bg px-2.5 text-sm text-text"
              >
                <option value="">Select category…</option>
                {categoryOpts.map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-text-2" htmlFor="case-status">
                Status
              </label>
              <select
                id="case-status"
                value={status}
                onChange={(e) => setStatus(e.target.value)}
                className="h-9 w-full rounded-md border border-border bg-bg px-2.5 text-sm text-text"
              >
                {statusOpts.length === 0 ? (
                  <option value="open">Open</option>
                ) : (
                  statusOpts.map((o) => (
                    <option key={o.value} value={o.value}>
                      {o.label}
                    </option>
                  ))
                )}
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-text-2" htmlFor="case-sharing">
                Sharing level
              </label>
              <select
                id="case-sharing"
                value={sharingLevel}
                onChange={(e) => setSharingLevel(e.target.value)}
                className="h-9 w-full rounded-md border border-border bg-bg px-2.5 text-sm text-text"
              >
                <option value="private">Private (assigned only)</option>
                <option value="branch">Branch</option>
                <option value="district">District</option>
                <option value="state">State</option>
              </select>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-text-2" htmlFor="case-fir">
                FIR / Reference number
              </label>
              <Input
                id="case-fir"
                value={firNumber}
                onChange={(e) => setFirNumber(e.target.value)}
                placeholder="FIR-2026-0142"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-text-2" htmlFor="case-occurred">
                Incident date & time
              </label>
              <Input
                id="case-occurred"
                type="datetime-local"
                value={occurredAt}
                onChange={(e) => setOccurredAt(e.target.value)}
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-text-2" htmlFor="case-priority">
                Priority
              </label>
              <select
                id="case-priority"
                value={priority}
                onChange={(e) => setPriority(e.target.value)}
                className="h-9 w-full rounded-md border border-border bg-bg px-2.5 text-sm text-text"
              >
                <option value="low">Low</option>
                <option value="medium">Medium</option>
                <option value="high">High</option>
                <option value="critical">Critical</option>
              </select>
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-text-2" htmlFor="case-loc">
              Location
            </label>
            <Input
              id="case-loc"
              value={locationText}
              onChange={(e) => setLocationText(e.target.value)}
              placeholder="Address or area description"
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-text-2" htmlFor="case-desc">
              Description
            </label>
            <textarea
              id="case-desc"
              rows={3}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              className="w-full rounded-md border border-border bg-bg px-3 py-2 text-sm text-text"
              placeholder="Summary of the incident or investigation scope..."
            />
          </div>

          {customFields.length > 0 && (
            <div className="space-y-3 border-t border-border pt-3">
              <h2 className="text-xs font-semibold uppercase tracking-wide text-text-3">
                Custom fields
              </h2>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                {customFields.map((cf) => (
                  <div key={cf.key}>
                    <label className="mb-1 block text-xs font-medium text-text-2">
                      {cf.label} {cf.required ? '*' : ''}
                    </label>
                    <Input
                      required={cf.required}
                      value={attributes[cf.key] ?? ''}
                      onChange={(e) =>
                        setAttributes((prev) => ({ ...prev, [cf.key]: e.target.value }))
                      }
                    />
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="flex items-center justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" onClick={() => navigate('/cases')}>
              Cancel
            </Button>
            <Button type="submit" disabled={createMut.isPending}>
              {createMut.isPending ? 'Creating…' : 'Create case'}
            </Button>
          </div>
        </form>
      </Card>
    </div>
  )
}
