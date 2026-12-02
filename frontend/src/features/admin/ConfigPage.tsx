import * as React from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowDown, ArrowUp, Plus } from 'lucide-react'
import { api, HttpError } from '../../api/client'
import { PageHeader } from '../../components/layout/AppShell'
import { Tabs } from '../../components/ui/Tabs'
import { Card, CardHeader } from '../../components/ui/Card'
import { Button } from '../../components/ui/Button'
import { Input, Textarea } from '../../components/ui/Input'
import { Select, Switch, Checkbox } from '../../components/ui/Select'
import { Badge, StatusBadge } from '../../components/ui/Badge'
import { Dialog } from '../../components/ui/Dialog'
import { toast } from '../../store/toast'

interface SettingItem {
  key: string
  value: unknown
  value_type: 'int' | 'number' | 'bool' | 'string' | 'json'
  min_value: number | null
  max_value: number | null
  group_name: string
  label: string
  description: string | null
}

interface OptionItem {
  id: string
  list_key: string
  value: string
  label: string
  sort_order: number
  is_active: boolean
  is_system: boolean
}

interface CustomFieldItem {
  id: string
  entity: 'person' | 'case'
  key: string
  label: string
  field_type: string
  is_required: boolean
  is_active: boolean
}

interface RuleItem {
  id: string
  name: string
  entity_type: string
  kind: string
  pattern: string | null
  normaliser: string
  confidence: number
  is_active: boolean
}

const OPTION_LIST_KEYS = [
  { value: 'case_status', label: 'Case statuses' },
  { value: 'case_priority', label: 'Case priorities' },
  { value: 'case_role', label: 'Person roles in case' },
  { value: 'crime_category', label: 'Crime categories' },
  { value: 'mo_tag', label: 'MO tags' },
  { value: 'doc_type', label: 'Document types' },
  { value: 'relationship_type', label: 'Relationship types' },
  { value: 'gender', label: 'Gender' },
  { value: 'txn_channel', label: 'Transaction channels' },
]

export function ConfigPage() {
  const queryClient = useQueryClient()
  const [tab, setTab] = React.useState('general')

  // Settings
  const { data: groupedSettings } = useQuery({
    queryKey: ['config', 'settings'],
    queryFn: () => api.get<Record<string, SettingItem[]>>('/config/settings'),
  })
  const [draftSettings, setDraftSettings] = React.useState<Record<string, unknown>>({})

  const saveSettingsMutation = useMutation({
    mutationFn: (values: Record<string, unknown>) => api.put('/config/settings', { values }),
    onSuccess: () => {
      setDraftSettings({})
      void queryClient.invalidateQueries({ queryKey: ['config'] })
      toast.success('Settings saved')
    },
    onError: (err) => {
      toast.error('Failed to save settings', err instanceof HttpError ? err.message : undefined)
    },
  })

  // Options
  const [selectedListKey, setSelectedListKey] = React.useState('crime_category')
  const { data: options } = useQuery({
    queryKey: ['config', 'options', selectedListKey],
    queryFn: () => api.get<OptionItem[]>(`/config/option-lists?list_key=${selectedListKey}`),
  })
  const [optModalOpen, setOptModalOpen] = React.useState(false)
  const [newOptValue, setNewOptValue] = React.useState('')
  const [newOptLabel, setNewOptLabel] = React.useState('')

  const createOptionMutation = useMutation({
    mutationFn: () =>
      api.post('/config/option-lists', {
        list_key: selectedListKey,
        value: newOptValue.trim().toLowerCase(),
        label: newOptLabel.trim(),
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['config'] })
      setOptModalOpen(false)
      setNewOptValue('')
      setNewOptLabel('')
      toast.success('Option added')
    },
    onError: (err) => {
      toast.error('Could not add option', err instanceof HttpError ? err.message : undefined)
    },
  })

  const toggleOptionMutation = useMutation({
    mutationFn: (o: OptionItem) =>
      api.patch(`/config/option-lists/${o.id}`, { is_active: !o.is_active }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['config'] })
      toast.success('Option updated')
    },
    onError: (err) => {
      toast.error('Update failed', err instanceof HttpError ? err.message : undefined)
    },
  })

  const reorderMutation = useMutation({
    mutationFn: (ids: string[]) =>
      api.post('/config/option-lists/reorder', { list_key: selectedListKey, ids }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['config'] })
    },
  })

  const moveOption = (index: number, delta: -1 | 1) => {
    if (!options) return
    const target = index + delta
    if (target < 0 || target >= options.length) return
    const ids = options.map((o) => o.id)
    const [removed] = ids.splice(index, 1)
    ids.splice(target, 0, removed)
    reorderMutation.mutate(ids)
  }

  // Custom fields
  const { data: customFields } = useQuery({
    queryKey: ['config', 'custom-fields'],
    queryFn: () => api.get<CustomFieldItem[]>('/config/custom-fields'),
  })
  const [cfModalOpen, setCfModalOpen] = React.useState(false)
  const [cfEntity, setCfEntity] = React.useState<'person' | 'case'>('person')
  const [cfKey, setCfKey] = React.useState('')
  const [cfLabel, setCfLabel] = React.useState('')
  const [cfType, setCfType] = React.useState('text')
  const [cfRequired, setCfRequired] = React.useState(false)

  const createFieldMutation = useMutation({
    mutationFn: () =>
      api.post('/config/custom-fields', {
        entity: cfEntity,
        key: cfKey.trim().toLowerCase(),
        label: cfLabel.trim(),
        field_type: cfType,
        is_required: cfRequired,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['config'] })
      setCfModalOpen(false)
      setCfKey('')
      setCfLabel('')
      toast.success('Custom field added')
    },
    onError: (err) => {
      toast.error('Could not add custom field', err instanceof HttpError ? err.message : undefined)
    },
  })

  // Extraction rules
  const { data: rules } = useQuery({
    queryKey: ['config', 'rules'],
    queryFn: () => api.get<RuleItem[]>('/config/extraction-rules'),
  })
  const [testText, setTestText] = React.useState(
    'Suspect called +91 9876543210 from vehicle KA01AB1234 regarding a/c 123456789012.',
  )
  const [testMatches, setTestMatches] = React.useState<
    { rule: string; type: string; text: string }[]
  >([])

  const testRulesMutation = useMutation({
    mutationFn: () =>
      api.post<{ matches: { rule: string; type: string; text: string }[] }>(
        '/config/extraction-rules/test',
        { text: testText },
      ),
    onSuccess: (res) => setTestMatches(res.matches),
  })

  const renderSettingsGroup = (groups: string[]) => {
    const items = groups.flatMap((g) => groupedSettings?.[g] ?? [])
    const dirtyCount = Object.keys(draftSettings).length
    const rankingWeightItems = items.filter((s) => s.key.startsWith('ranking.weight_'))
    const rankingWeightTotal = rankingWeightItems.reduce((acc, s) => {
      const v = s.key in draftSettings ? draftSettings[s.key] : s.value
      return acc + Number(v ?? 0)
    }, 0)
    const invalidWeightSum =
      rankingWeightItems.length > 0 && Math.abs(rankingWeightTotal - 1) >= 0.01
    return (
      <Card>
        <CardHeader
          title="Settings"
          actions={
            <Button
              disabled={dirtyCount === 0 || invalidWeightSum}
              loading={saveSettingsMutation.isPending}
              onClick={() => saveSettingsMutation.mutate(draftSettings)}
            >
              Save changes ({dirtyCount})
            </Button>
          }
        />
        {rankingWeightItems.length > 0 && (
          <div
            className={`mb-4 rounded border px-3 py-2 text-xs ${
              invalidWeightSum
                ? 'border-danger/40 bg-danger-soft text-danger'
                : 'border-border bg-surface-2 text-text-2'
            }`}
          >
            Attention weight total: <strong>{rankingWeightTotal.toFixed(2)}</strong> / 1.00
          </div>
        )}
        <div className="space-y-4">
          {items.map((s) => {
            const val = s.key in draftSettings ? draftSettings[s.key] : s.value
            const setVal = (next: unknown) =>
              setDraftSettings((prev) => ({ ...prev, [s.key]: next }))
            if (s.value_type === 'bool') {
              return (
                <div key={s.key} className="flex items-center justify-between border-b border-border pb-3">
                  <div>
                    <p className="text-sm font-medium text-text">{s.label}</p>
                    {s.description && <p className="text-2xs text-text-3">{s.description}</p>}
                  </div>
                  <Switch label="" checked={Boolean(val)} onChange={setVal} />
                </div>
              )
            }
            if (s.value_type === 'int' || s.value_type === 'number') {
              return (
                <div key={s.key} className="grid grid-cols-1 gap-2 border-b border-border pb-3 sm:grid-cols-2">
                  <div>
                    <p className="text-sm font-medium text-text">{s.label}</p>
                    {s.description && <p className="text-2xs text-text-3">{s.description}</p>}
                  </div>
                  <Input
                    type="number"
                    value={String(val ?? '')}
                    step={s.value_type === 'number' ? 'any' : '1'}
                    onChange={(e) => {
                      const num =
                        s.value_type === 'int'
                          ? parseInt(e.target.value, 10)
                          : parseFloat(e.target.value)
                      if (!Number.isNaN(num)) setVal(num)
                    }}
                  />
                </div>
              )
            }
            if (s.value_type === 'string') {
              return (
                <div key={s.key} className="grid grid-cols-1 gap-2 border-b border-border pb-3 sm:grid-cols-2">
                  <div>
                    <p className="text-sm font-medium text-text">{s.label}</p>
                    {s.description && <p className="text-2xs text-text-3">{s.description}</p>}
                  </div>
                  <Input value={String(val ?? '')} onChange={(e) => setVal(e.target.value)} />
                </div>
              )
            }
            return null
          })}
        </div>
      </Card>
    )
  }

  return (
    <div>
      <PageHeader
        breadcrumb="Administration"
        title="Configuration"
        subtitle="Manage dynamic settings, option lists, custom fields, and extraction rules without restarting."
      />

      <Tabs
        className="mb-6"
        activeKey={tab}
        onChange={setTab}
        items={[
          { key: 'general', label: 'General & Security' },
          { key: 'options', label: 'Option lists' },
          { key: 'fields', label: 'Custom fields' },
          { key: 'rules', label: 'Extraction rules' },
          { key: 'analysis', label: 'Analysis & Storage' },
        ]}
      />

      {tab === 'general' && renderSettingsGroup(['general', 'security'])}

      {tab === 'analysis' &&
        renderSettingsGroup(['ingest', 'dedupe', 'graph', 'ranking', 'finance', 'similar', 'hotspots', 'llm', 'notifications'])}

      {tab === 'options' && (
        <Card>
          <CardHeader
            title="Option lists"
            actions={
              <Button size="sm" onClick={() => setOptModalOpen(true)}>
                <Plus className="h-4 w-4" aria-hidden="true" />
                <span>Add option</span>
              </Button>
            }
          />
          <div className="mb-4 max-w-xs">
            <Select
              label="List"
              options={OPTION_LIST_KEYS}
              value={selectedListKey}
              onChange={(e) => setSelectedListKey(e.target.value)}
            />
          </div>
          <ul className="divide-y divide-border">
            {(options ?? []).map((opt, idx) => (
              <li key={opt.id} className="flex items-center justify-between py-2.5 text-sm">
                <div className="flex items-center gap-2.5">
                  <span className="font-medium text-text">{opt.label}</span>
                  <span className="font-mono text-2xs text-text-3">{opt.value}</span>
                  {opt.is_system && <Badge variant="neutral">System</Badge>}
                  {!opt.is_active && <Badge variant="warning">Inactive</Badge>}
                </div>
                <div className="flex items-center gap-1">
                  <Button
                    variant="ghost"
                    size="sm"
                    disabled={idx === 0}
                    aria-label="Move up"
                    onClick={() => moveOption(idx, -1)}
                  >
                    <ArrowUp className="h-3.5 w-3.5" aria-hidden="true" />
                  </Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    disabled={idx === (options?.length ?? 0) - 1}
                    aria-label="Move down"
                    onClick={() => moveOption(idx, 1)}
                  >
                    <ArrowDown className="h-3.5 w-3.5" aria-hidden="true" />
                  </Button>
                  {!opt.is_system && (
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => toggleOptionMutation.mutate(opt)}
                    >
                      {opt.is_active ? 'Deactivate' : 'Activate'}
                    </Button>
                  )}
                </div>
              </li>
            ))}
          </ul>

          <Dialog
            open={optModalOpen}
            onClose={() => setOptModalOpen(false)}
            title="Add option"
            footer={
              <>
                <Button variant="secondary" onClick={() => setOptModalOpen(false)}>
                  Cancel
                </Button>
                <Button
                  loading={createOptionMutation.isPending}
                  disabled={!newOptValue.trim() || !newOptLabel.trim()}
                  onClick={() => createOptionMutation.mutate()}
                >
                  Add
                </Button>
              </>
            }
          >
            <div className="space-y-4">
              <Input
                label="Machine value (snake_case)"
                required
                value={newOptValue}
                onChange={(e) => setNewOptValue(e.target.value)}
                placeholder="cyber_fraud"
                className="font-mono"
              />
              <Input
                label="Display label"
                required
                value={newOptLabel}
                onChange={(e) => setNewOptLabel(e.target.value)}
                placeholder="Cyber fraud"
              />
            </div>
          </Dialog>
        </Card>
      )}

      {tab === 'fields' && (
        <Card>
          <CardHeader
            title="Custom fields"
            actions={
              <Button size="sm" onClick={() => setCfModalOpen(true)}>
                <Plus className="h-4 w-4" aria-hidden="true" />
                <span>Add field</span>
              </Button>
            }
          />
          <ul className="divide-y divide-border">
            {(customFields ?? []).map((cf) => (
              <li key={cf.id} className="flex items-center justify-between py-2.5 text-sm">
                <div className="flex items-center gap-2.5">
                  <Badge variant="accent">{cf.entity}</Badge>
                  <span className="font-medium text-text">{cf.label}</span>
                  <span className="font-mono text-2xs text-text-3">{cf.key}</span>
                  <Badge>{cf.field_type}</Badge>
                  {cf.is_required && <Badge variant="warning">Required</Badge>}
                </div>
                <StatusBadge status={cf.is_active ? 'done' : 'skipped'} label={cf.is_active ? 'Active' : 'Inactive'} />
              </li>
            ))}
            {(!customFields || customFields.length === 0) && (
              <li className="py-6 text-center text-sm text-text-3">No custom fields defined yet.</li>
            )}
          </ul>

          <Dialog
            open={cfModalOpen}
            onClose={() => setCfModalOpen(false)}
            title="Add custom field"
            footer={
              <>
                <Button variant="secondary" onClick={() => setCfModalOpen(false)}>
                  Cancel
                </Button>
                <Button
                  loading={createFieldMutation.isPending}
                  disabled={!cfKey.trim() || !cfLabel.trim()}
                  onClick={() => createFieldMutation.mutate()}
                >
                  Add field
                </Button>
              </>
            }
          >
            <div className="space-y-4">
              <Select
                label="Entity"
                value={cfEntity}
                onChange={(e) => setCfEntity(e.target.value as 'person' | 'case')}
                options={[
                  { value: 'person', label: 'Person' },
                  { value: 'case', label: 'Case' },
                ]}
              />
              <Input
                label="Key (immutable)"
                required
                value={cfKey}
                onChange={(e) => setCfKey(e.target.value)}
                placeholder="passport_country"
                className="font-mono"
              />
              <Input
                label="Label"
                required
                value={cfLabel}
                onChange={(e) => setCfLabel(e.target.value)}
                placeholder="Passport country"
              />
              <Select
                label="Type"
                value={cfType}
                onChange={(e) => setCfType(e.target.value)}
                options={[
                  { value: 'text', label: 'Text' },
                  { value: 'number', label: 'Number' },
                  { value: 'date', label: 'Date' },
                  { value: 'boolean', label: 'Yes / No' },
                ]}
              />
              <Checkbox
                label="Required field"
                checked={cfRequired}
                onChange={(e) => setCfRequired(e.target.checked)}
              />
            </div>
          </Dialog>
        </Card>
      )}

      {tab === 'rules' && (
        <div className="space-y-6">
          <Card>
            <CardHeader title="Test extraction rules" />
            <div className="space-y-3">
              <Textarea
                label="Sample text"
                value={testText}
                onChange={(e) => setTestText(e.target.value)}
              />
              <Button size="sm" loading={testRulesMutation.isPending} onClick={() => testRulesMutation.mutate()}>
                Run test
              </Button>
              {testMatches.length > 0 && (
                <div className="flex flex-wrap gap-2 pt-2">
                  {testMatches.map((m, idx) => (
                    <Badge key={idx} variant="accent">
                      {m.type}: <span className="font-mono">{m.text}</span> ({m.rule})
                    </Badge>
                  ))}
                </div>
              )}
            </div>
          </Card>

          <Card>
            <CardHeader title="Active regex rules" />
            <ul className="divide-y divide-border text-xs">
              {(rules ?? []).map((r) => (
                <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                  <div>
                    <span className="font-medium text-sm text-text">{r.name}</span>
                    <Badge variant="neutral" className="ml-2">{r.entity_type}</Badge>
                    {r.pattern && (
                      <p className="mt-1 font-mono text-2xs text-text-3 break-all">{r.pattern}</p>
                    )}
                  </div>
                  <StatusBadge status={r.is_active ? 'done' : 'skipped'} label={r.is_active ? 'Active' : 'Off'} />
                </li>
              ))}
            </ul>
          </Card>
        </div>
      )}
    </div>
  )
}
