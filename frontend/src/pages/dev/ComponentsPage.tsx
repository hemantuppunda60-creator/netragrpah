import * as React from 'react'
import { Button } from '../../components/ui/Button'
import { Input, Textarea } from '../../components/ui/Input'
import { Select, Combobox, Checkbox, Switch, RadioGroup, DatePicker } from '../../components/ui/Select'
import { Badge, StatusBadge, RiskBadge } from '../../components/ui/Badge'
import { Card, CardHeader } from '../../components/ui/Card'
import { Tabs } from '../../components/ui/Tabs'
import { Dialog, Drawer, ConfirmDialog } from '../../components/ui/Dialog'
import { Banner } from '../../components/common/Banner'
import { EmptyState } from '../../components/common/EmptyState'
import { ErrorState } from '../../components/common/ErrorState'
import { StatCard } from '../../components/common/StatCard'
import { Stepper } from '../../components/common/Stepper'
import { DataTable, type ColumnDef } from '../../components/common/DataTable'
import { FileDropzone } from '../../components/common/FileDropzone'
import { CitationChip } from '../../components/common/CitationChip'
import { KeyValueList } from '../../components/common/KeyValueList'
import { Timeline } from '../../components/common/Timeline'
import { Skeleton } from '../../components/common/Skeletons'
import { ThemeToggle } from '../../components/layout/ThemeToggle'
import { LiveIndicator } from '../../components/layout/LiveIndicator'
import { toast } from '../../store/toast'

interface DemoRow {
  id: string
  code: string
  name: string
  status: string
}

const DEMO_ROWS: DemoRow[] = [
  { id: '1', code: 'P-0000001', name: 'Ravi Kumar', status: 'suspect' },
  { id: '2', code: 'P-0000002', name: 'Anita Sharma', status: 'recorded' },
  { id: '3', code: 'P-0000003', name: 'Vikram Rao', status: 'convicted' },
]

export function ComponentsPage() {
  const [comboVal, setComboVal] = React.useState('opt1')
  const [switchVal, setSwitchVal] = React.useState(true)
  const [radioVal, setRadioVal] = React.useState('a')
  const [tab, setTab] = React.useState('overview')
  const [dialogOpen, setDialogOpen] = React.useState(false)
  const [drawerOpen, setDrawerOpen] = React.useState(false)
  const [confirmOpen, setConfirmOpen] = React.useState(false)
  const [files, setFiles] = React.useState<File[]>([])

  const columns: ColumnDef<DemoRow>[] = [
    { key: 'code', header: 'Code', sortable: true, render: (r) => <span className="font-mono text-xs">{r.code}</span> },
    { key: 'name', header: 'Name', sortable: true, render: (r) => r.name },
    { key: 'status', header: 'Status', render: (r) => <StatusBadge status={r.status} /> },
  ]

  return (
    <div className="min-h-screen bg-bg text-text p-6">
      <div className="mx-auto max-w-5xl space-y-8">
        <header className="flex flex-wrap items-center justify-between gap-4 border-b border-border pb-4">
          <div>
            <h1 className="text-lg font-semibold text-text">NetraGraph Design System (§13.5)</h1>
            <p className="text-sm text-text-2">Development-only component showcase in light and dark themes.</p>
          </div>
          <div className="flex items-center gap-3">
            <LiveIndicator status="connected" />
            <LiveIndicator status="reconnecting" />
            <ThemeToggle />
          </div>
        </header>

        <Card>
          <CardHeader title="Buttons" />
          <div className="flex flex-wrap items-center gap-3">
            <Button variant="primary" size="sm">Primary sm</Button>
            <Button variant="primary" size="md">Primary md</Button>
            <Button variant="primary" size="lg">Primary lg</Button>
            <Button variant="secondary">Secondary</Button>
            <Button variant="ghost">Ghost</Button>
            <Button variant="danger">Danger</Button>
            <Button loading>Loading</Button>
          </div>
        </Card>

        <Card>
          <CardHeader title="Form Controls" />
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <Input label="Officer ID" required placeholder="OFF-101" helper="Service number" />
            <Input label="With Error" error="This field is required." defaultValue="bad" />
            <Select
              label="Role"
              options={[
                { value: 'station_operator', label: 'Station Operator' },
                { value: 'investigating_officer', label: 'Investigating Officer' },
              ]}
            />
            <Combobox
              label="Combobox"
              value={comboVal}
              onChange={setComboVal}
              options={[
                { value: 'opt1', label: 'Option One' },
                { value: 'opt2', label: 'Option Two' },
              ]}
            />
            <DatePicker label="Date" />
            <Textarea label="Notes" placeholder="Enter notes…" />
            <div className="space-y-3">
              <Checkbox label="Acknowledge audit policy" defaultChecked />
              <Switch label="Enable TOTP" checked={switchVal} onChange={setSwitchVal} />
            </div>
            <RadioGroup
              name="demo-radio"
              label="Sharing level"
              value={radioVal}
              onChange={setRadioVal}
              options={[
                { value: 'a', label: 'Branch' },
                { value: 'b', label: 'District' },
              ]}
            />
          </div>
        </Card>

        <Card>
          <CardHeader title="Badges & Statuses" />
          <div className="flex flex-wrap items-center gap-2">
            <Badge>Neutral</Badge>
            <Badge variant="accent">Accent</Badge>
            <StatusBadge status="recorded" />
            <StatusBadge status="suspect" />
            <StatusBadge status="accused" />
            <StatusBadge status="convicted" />
            <StatusBadge status="open" />
            <StatusBadge status="under_investigation" />
            <StatusBadge status="closed" />
            <RiskBadge level="flagged" />
          </div>
        </Card>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <StatCard title="Open cases" value={42} delta="+4 this week" onClick={() => {}} />
          <StatCard title="Empty stat" value={null} />
          <StatCard title="Loading stat" value={0} loading />
        </div>

        <Card>
          <CardHeader title="Tabs & Stepper" />
          <Tabs
            items={[
              { key: 'overview', label: 'Overview' },
              { key: 'evidence', label: 'Evidence', badge: 12 },
              { key: 'graph', label: 'Graph' },
            ]}
            activeKey={tab}
            onChange={setTab}
            className="mb-6"
          />
          <Stepper
            steps={[
              { key: '1', label: 'Upload' },
              { key: '2', label: 'Map columns' },
              { key: '3', label: 'Validate' },
              { key: '4', label: 'Import' },
            ]}
            currentIndex={1}
          />
        </Card>

        <DataTable
          columns={columns}
          rows={DEMO_ROWS}
          rowKey={(r) => r.id}
          total={3}
          page={1}
          pageSize={25}
          onPageChange={() => {}}
          onPageSizeChange={() => {}}
        />

        <div className="space-y-3">
          <Banner variant="info" title="Rules changed" description="Re-run analysis to update scores." />
          <Banner variant="warning" title="Analysis out of date" />
          <Banner variant="danger" title="Ingest failed" />
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <EmptyState
            title="No cases yet"
            description="Create a case to start collecting evidence."
            actionLabel="New case"
            onAction={() => toast.info('Action clicked')}
          />
          <ErrorState
            message="Could not load graph."
            requestId="req-91a8b2"
            onRetry={() => toast.success('Retrying…')}
          />
        </div>

        <Card>
          <CardHeader title="Overlays & Toasts" />
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" onClick={() => setDialogOpen(true)}>Open Dialog</Button>
            <Button variant="secondary" onClick={() => setDrawerOpen(true)}>Open Drawer</Button>
            <Button variant="danger" onClick={() => setConfirmOpen(true)}>Open Confirm</Button>
            <Button variant="secondary" onClick={() => toast.success('Saved changes')}>Toast Success</Button>
            <Button variant="secondary" onClick={() => toast.error('Upload failed', 'File is password protected.')}>Toast Error</Button>
          </div>
          <Dialog open={dialogOpen} onClose={() => setDialogOpen(false)} title="Sample Dialog">
            <p className="text-sm text-text-2">Dialog body content.</p>
          </Dialog>
          <Drawer open={drawerOpen} onClose={() => setDrawerOpen(false)} title="Sample Drawer">
            <p className="text-sm text-text-2">Drawer body content (420px).</p>
          </Drawer>
          <ConfirmDialog
            open={confirmOpen}
            onClose={() => setConfirmOpen(false)}
            onConfirm={() => setConfirmOpen(false)}
            title="Delete evidence?"
            description="Soft-delete FIR_2026.pdf from this case."
            confirmLabel="Delete"
            destructive
          />
        </Card>

        <Card>
          <CardHeader title="KeyValueList, Citations, Timeline, Dropzone, Skeleton" />
          <div className="space-y-6">
            <KeyValueList
              items={[
                { label: 'Person code', value: 'P-0000042', mono: true },
                { label: 'Phone', value: '******3210', mono: true, masked: true },
              ]}
            />
            <div className="flex gap-2">
              <CitationChip label="FIR_2026.pdf p.2" onClick={() => {}} />
              <CitationChip label="Restricted source" unavailable />
            </div>
            <Timeline
              items={[
                { id: '1', timestamp: new Date(), text: 'Analysis completed', meta: 'By Inspector Rao' },
                { id: '2', timestamp: new Date(Date.now() - 3600_000), text: 'Evidence uploaded' },
              ]}
            />
            <FileDropzone files={files} onChange={setFiles} />
            <Skeleton className="h-8 w-full" />
          </div>
        </Card>
      </div>
    </div>
  )
}
