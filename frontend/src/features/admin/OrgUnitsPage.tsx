import * as React from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Building2, Plus } from 'lucide-react'
import { api, HttpError } from '../../api/client'
import type { OrgUnitNode } from '../../api/types'
import { PageHeader } from '../../components/layout/AppShell'
import { Card } from '../../components/ui/Card'
import { Button } from '../../components/ui/Button'
import { Badge } from '../../components/ui/Badge'
import { Input } from '../../components/ui/Input'
import { Select } from '../../components/ui/Select'
import { Dialog } from '../../components/ui/Dialog'
import { EmptyState } from '../../components/common/EmptyState'
import { Skeleton } from '../../components/common/Skeletons'
import { toast } from '../../store/toast'

function OrgTreeItem({
  node,
  depth = 0,
  onAddChild,
}: {
  node: OrgUnitNode
  depth?: number
  onAddChild: (parent: OrgUnitNode) => void
}) {
  const canHaveChildren = node.level !== 'branch'
  return (
    <div style={{ marginLeft: depth * 20 }} className="border-l border-border pl-4 py-1.5">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-sm border border-border bg-surface px-3 py-2">
        <div className="flex items-center gap-2.5">
          <Building2 className="h-4 w-4 text-text-3 shrink-0" aria-hidden="true" />
          <span className="font-medium text-sm text-text">{node.name}</span>
          <span className="font-mono text-2xs text-text-2">{node.code}</span>
          <Badge variant={node.level === 'state' ? 'accent' : 'neutral'}>{node.level}</Badge>
        </div>
        {canHaveChildren && (
          <Button variant="ghost" size="sm" onClick={() => onAddChild(node)}>
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Add {node.level === 'state' ? 'district / branch' : 'branch'}</span>
          </Button>
        )}
      </div>
      {node.children?.map((child) => (
        <OrgTreeItem key={child.id} node={child} depth={depth + 1} onAddChild={onAddChild} />
      ))}
    </div>
  )
}

export function OrgUnitsPage() {
  const queryClient = useQueryClient()
  const [modalOpen, setModalOpen] = React.useState(false)
  const [parent, setParent] = React.useState<OrgUnitNode | null>(null)
  const [level, setLevel] = React.useState<'state' | 'district' | 'branch'>('state')
  const [name, setName] = React.useState('')
  const [code, setCode] = React.useState('')
  const [address, setAddress] = React.useState('')

  const { data: tree, isLoading } = useQuery({
    queryKey: ['org-units', 'tree'],
    queryFn: () => api.get<OrgUnitNode[]>('/org-units/tree'),
  })

  const openCreateRoot = () => {
    setParent(null)
    setLevel('state')
    setName('')
    setCode('')
    setAddress('')
    setModalOpen(true)
  }

  const openAddChild = (p: OrgUnitNode) => {
    setParent(p)
    setLevel(p.level === 'state' ? 'district' : 'branch')
    setName('')
    setCode('')
    setAddress('')
    setModalOpen(true)
  }

  const createMutation = useMutation({
    mutationFn: () =>
      api.post('/org-units', {
        level,
        parent_id: parent ? parent.id : null,
        name: name.trim(),
        code: code.trim().toUpperCase(),
        address: address.trim() || null,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['org-units'] })
      setModalOpen(false)
      toast.success('Organisation unit created')
    },
    onError: (err) => {
      toast.error('Could not create unit', err instanceof HttpError ? err.message : undefined)
    },
  })

  return (
    <div>
      <PageHeader
        breadcrumb="Administration"
        title="Organisation"
        subtitle="Hierarchy of state, district, and branch units."
        actions={
          <Button onClick={openCreateRoot}>
            <Plus className="h-4 w-4" aria-hidden="true" />
            <span>Add state</span>
          </Button>
        }
      />

      {isLoading ? (
        <Skeleton className="h-48 w-full" />
      ) : !tree || tree.length === 0 ? (
        <EmptyState
          icon={Building2}
          title="No organisation units yet"
          description="Create your root state unit first, then add districts and branches."
          actionLabel="Add state"
          onAction={openCreateRoot}
        />
      ) : (
        <Card className="space-y-2">
          {tree.map((root) => (
            <OrgTreeItem key={root.id} node={root} onAddChild={openAddChild} />
          ))}
        </Card>
      )}

      <Dialog
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={parent ? `Add unit under ${parent.name}` : 'Create state unit'}
        footer={
          <>
            <Button variant="secondary" onClick={() => setModalOpen(false)}>
              Cancel
            </Button>
            <Button
              loading={createMutation.isPending}
              disabled={!name.trim() || !code.trim()}
              onClick={() => createMutation.mutate()}
            >
              Create
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          {parent && parent.level === 'state' ? (
            <Select
              label="Level"
              value={level}
              onChange={(e) => setLevel(e.target.value as 'district' | 'branch')}
              options={[
                { value: 'district', label: 'District' },
                { value: 'branch', label: 'Branch (directly under state)' },
              ]}
            />
          ) : (
            <Input label="Level" value={level} disabled />
          )}
          <Input
            label="Name"
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="North Station"
          />
          <Input
            label="Code"
            required
            value={code}
            onChange={(e) => setCode(e.target.value.toUpperCase())}
            placeholder="NGPS"
            helper="2-10 uppercase letters or digits (used in case codes)."
            className="font-mono"
          />
          <Input label="Address" value={address} onChange={(e) => setAddress(e.target.value)} />
        </div>
      </Dialog>
    </div>
  )
}
