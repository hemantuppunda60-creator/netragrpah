import * as React from 'react'
import { Link, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Copy } from 'lucide-react'
import { api, HttpError } from '../../api/client'
import { useAuthStore } from '../../store/auth'
import { usePublicConfig } from '../../hooks/usePublicConfig'
import { PageHeader } from '../../components/layout/AppShell'
import { Card, CardHeader } from '../../components/ui/Card'
import { Tabs } from '../../components/ui/Tabs'
import { Button } from '../../components/ui/Button'
import { Badge, StatusBadge } from '../../components/ui/Badge'
import { Dialog } from '../../components/ui/Dialog'
import { Select } from '../../components/ui/Select'
import { Textarea } from '../../components/ui/Input'
import { KeyValueList } from '../../components/common/KeyValueList'
import { Timeline } from '../../components/common/Timeline'
import { EmptyState } from '../../components/common/EmptyState'
import { Skeleton } from '../../components/common/Skeletons'
import { toast } from '../../store/toast'

interface PersonProfile {
  id: string
  person_code: string
  full_name: string
  aliases: string[]
  gender: string | null
  date_of_birth: string | null
  approx_age: number | null
  address_text: string | null
  status: string
  status_reason: string | null
  sharing_level: string
  crime_categories: string[]
  attributes: Record<string, unknown>
  notes: string | null
  masked: boolean
  identifiers: { id: string; kind: string; raw_value: string; label?: string | null; masked?: boolean }[]
}

export function PersonProfilePage() {
  const { personCode } = useParams<{ personCode: string }>()
  const queryClient = useQueryClient()
  const { hasPermission } = useAuthStore()
  const { data: pubConfig } = usePublicConfig()

  const [tab, setTab] = React.useState('overview')
  const [statusModalOpen, setStatusModalOpen] = React.useState(false)
  const [nextStatus, setNextStatus] = React.useState('suspect')
  const [statusReason, setStatusReason] = React.useState('')

  const { data: person, isLoading } = useQuery({
    queryKey: ['persons', personCode],
    queryFn: () => api.get<PersonProfile>(`/persons/${personCode}`),
    enabled: Boolean(personCode),
  })

  const { data: timeline } = useQuery({
    queryKey: ['persons', personCode, 'timeline'],
    queryFn: () =>
      api.get<{ id: number; ts: string; officer_id: string | null; action: string }[]>(
        `/persons/${personCode}/timeline`,
      ),
    enabled: Boolean(personCode) && tab === 'history',
  })

  const { data: personCasesData } = useQuery({
    queryKey: ['person', personCode, 'cases'],
    queryFn: () =>
      api.get<{
        items: Array<{
          id: string
          case_code: string
          title: string
          status: string
          category: string | null
          role_in_case: string | null
        }>
        restricted_count: number
      }>(`/persons/${personCode}/cases`),
    enabled: Boolean(personCode) && tab === 'cases',
  })

  const statusMutation = useMutation({
    mutationFn: () =>
      api.post(`/persons/${personCode}/status`, {
        status: nextStatus,
        reason: statusReason.trim(),
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['persons', personCode] })
      setStatusModalOpen(false)
      setStatusReason('')
      toast.success('Status updated')
    },
    onError: (err) => {
      toast.error('Could not update status', err instanceof HttpError ? err.message : undefined)
    },
  })

  if (isLoading || !person) {
    return <Skeleton className="h-64 w-full" />
  }

  const customFieldDefs = pubConfig?.custom_fields?.person ?? []

  return (
    <div>
      <PageHeader
        breadcrumb={`Registry / ${person.person_code}`}
        title={person.full_name}
        actions={
          <div className="flex items-center gap-2">
            <StatusBadge status={person.status} />
            {hasPermission('registry.set_status') && (
              <Button
                variant="secondary"
                size="sm"
                onClick={() => {
                  setNextStatus(person.status)
                  setStatusModalOpen(true)
                }}
              >
                Change status
              </Button>
            )}
          </div>
        }
      />

      <Tabs
        className="mb-6"
        activeKey={tab}
        onChange={setTab}
        items={[
          { key: 'overview', label: 'Overview' },
          { key: 'cases', label: 'Cases' },
          { key: 'history', label: 'History' },
        ]}
      />

      {tab === 'overview' && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          <div className="space-y-6 lg:col-span-2">
            <Card>
              <CardHeader title="Profile details" />
              <KeyValueList
                items={[
                  { label: 'Person code', value: person.person_code, mono: true },
                  { label: 'Gender', value: person.gender ?? '—' },
                  { label: 'Date of birth', value: person.date_of_birth ?? '—', masked: person.masked },
                  { label: 'Address', value: person.address_text ?? '—', masked: person.masked },
                  { label: 'Sharing level', value: person.sharing_level },
                  {
                    label: 'Aliases',
                    value: person.aliases.length > 0 ? person.aliases.join(', ') : '—',
                  },
                  ...customFieldDefs.map((cf) => ({
                    label: cf.label,
                    value: String(person.attributes?.[cf.key] ?? '—'),
                  })),
                ]}
              />
            </Card>

            <Card>
              <CardHeader title="Identifiers" />
              {person.identifiers.length === 0 ? (
                <p className="text-sm text-text-3">No identifiers recorded.</p>
              ) : (
                <ul className="divide-y divide-border text-sm">
                  {person.identifiers.map((ident) => (
                    <li key={ident.id} className="flex items-center justify-between py-2.5">
                      <div className="flex items-center gap-2.5">
                        <Badge>{ident.kind}</Badge>
                        <span className="font-mono text-xs text-text">{ident.raw_value}</span>
                      </div>
                      {!ident.masked && (
                        <Button
                          variant="ghost"
                          size="sm"
                          aria-label="Copy identifier"
                          onClick={() => {
                            void navigator.clipboard.writeText(ident.raw_value)
                            toast.success('Copied')
                          }}
                        >
                          <Copy className="h-3.5 w-3.5" aria-hidden="true" />
                        </Button>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </div>

          <div className="space-y-6">
            <Card>
              <CardHeader title="Status & notes" />
              <p className="text-xs text-text-2">
                {person.status_reason ?? 'Recorded in registry. Only an authorised officer can change status.'}
              </p>
              {person.notes && !person.masked && (
                <p className="mt-3 border-t border-border pt-3 text-sm text-text">{person.notes}</p>
              )}
            </Card>
          </div>
        </div>
      )}

      {tab === 'cases' && (
        <div className="space-y-4">
          {!personCasesData || (personCasesData.items.length === 0 && personCasesData.restricted_count === 0) ? (
            <EmptyState
              title="No linked cases"
              description="Cases linked to this person will appear here."
            />
          ) : (
            <Card>
              <CardHeader title={`Linked cases (${personCasesData.items.length})`} />
              <div className="divide-y divide-border text-xs">
                {personCasesData.items.map((c) => (
                  <div key={c.id} className="flex items-center justify-between py-2.5">
                    <div>
                      <Link to={`/cases/${c.id}`} className="font-medium text-accent hover:underline">
                        {c.case_code} — {c.title}
                      </Link>
                      <div className="text-text-3">
                        {c.category || 'Uncategorised'}
                        {c.role_in_case ? ` · Role: ${c.role_in_case}` : ''}
                      </div>
                    </div>
                    <Badge variant="neutral">{c.status}</Badge>
                  </div>
                ))}
              </div>
              {personCasesData.restricted_count > 0 && (
                <p className="mt-3 text-xs text-text-3">
                  Also linked to {personCasesData.restricted_count} restricted branch case(s).
                </p>
              )}
            </Card>
          )}
        </div>
      )}

      {tab === 'history' && (
        <Card>
          <CardHeader title="Audit history" />
          <Timeline
            items={(timeline ?? []).map((ev) => ({
              id: String(ev.id),
              timestamp: ev.ts,
              text: ev.action,
              meta: ev.officer_id ?? 'system',
            }))}
          />
        </Card>
      )}

      <Dialog
        open={statusModalOpen}
        onClose={() => setStatusModalOpen(false)}
        title="Change person status"
        description="A documented reason (10-500 characters) is required and audited."
        footer={
          <>
            <Button variant="secondary" onClick={() => setStatusModalOpen(false)}>
              Cancel
            </Button>
            <Button
              loading={statusMutation.isPending}
              disabled={statusReason.trim().length < 10}
              onClick={() => statusMutation.mutate()}
            >
              Update status
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <Select
            label="Status"
            value={nextStatus}
            onChange={(e) => setNextStatus(e.target.value)}
            options={[
              { value: 'recorded', label: 'Recorded' },
              { value: 'suspect', label: 'Suspect' },
              { value: 'accused', label: 'Accused' },
              { value: 'convicted', label: 'Convicted' },
            ]}
          />
          <Textarea
            label="Reason"
            required
            value={statusReason}
            onChange={(e) => setStatusReason(e.target.value)}
            placeholder="State the documented basis for this status change…"
          />
        </div>
      </Dialog>
    </div>
  )
}
