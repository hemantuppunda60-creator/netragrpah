import * as React from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Copy, KeyRound, Plus, ShieldOff, UserCheck, UserX } from 'lucide-react'
import { api, HttpError } from '../../api/client'
import type { OrgUnitNode, Page } from '../../api/types'
import { PageHeader } from '../../components/layout/AppShell'
import { DataTable, type ColumnDef } from '../../components/common/DataTable'
import { Button } from '../../components/ui/Button'
import { Input } from '../../components/ui/Input'
import { Select } from '../../components/ui/Select'
import { Badge, StatusBadge } from '../../components/ui/Badge'
import { Drawer, Dialog } from '../../components/ui/Dialog'
import { toast } from '../../store/toast'

interface UserRow {
  id: string
  officer_id: string
  full_name: string
  email: string | null
  rank_title: string | null
  phone: string | null
  role: string
  branch_id: string | null
  is_active: boolean
  totp_enabled: boolean
  last_login_at: string | null
  temporary_password?: string
}

const ROLE_OPTIONS = [
  { value: 'station_operator', label: 'Station Operator' },
  { value: 'investigating_officer', label: 'Investigating Officer' },
  { value: 'crime_analyst', label: 'Crime Analyst' },
  { value: 'administrator', label: 'Administrator' },
]

function flattenBranches(nodes: OrgUnitNode[]): { value: string; label: string }[] {
  const out: { value: string; label: string }[] = []
  const walk = (list: OrgUnitNode[]) => {
    for (const n of list) {
      out.push({ value: n.id, label: `${n.name} (${n.code}) [${n.level}]` })
      if (n.children?.length) walk(n.children)
    }
  }
  walk(nodes)
  return out
}

export function UsersPage() {
  const queryClient = useQueryClient()
  const [page, setPage] = React.useState(1)
  const [pageSize, setPageSize] = React.useState(25)
  const [q, setQ] = React.useState('')
  const [roleFilter, setRoleFilter] = React.useState('')
  const [drawerOpen, setDrawerOpen] = React.useState(false)

  const [officerId, setOfficerId] = React.useState('')
  const [fullName, setFullName] = React.useState('')
  const [email, setEmail] = React.useState('')
  const [role, setRole] = React.useState('station_operator')
  const [branchId, setBranchId] = React.useState('')

  const [tempPasswordInfo, setTempPasswordInfo] = React.useState<{
    officer_id: string
    password: string
  } | null>(null)

  const { data, isLoading } = useQuery({
    queryKey: ['users', page, pageSize, q, roleFilter],
    queryFn: () => {
      const params = new URLSearchParams({ page: String(page), page_size: String(pageSize) })
      if (q.trim()) params.set('q', q.trim())
      if (roleFilter) params.set('role', roleFilter)
      return api.get<Page<UserRow>>(`/users?${params.toString()}`)
    },
  })

  const { data: orgTree } = useQuery({
    queryKey: ['org-units', 'tree'],
    queryFn: () => api.get<OrgUnitNode[]>('/org-units/tree'),
  })

  const branchOptions = React.useMemo(() => flattenBranches(orgTree ?? []), [orgTree])

  const createMutation = useMutation({
    mutationFn: () =>
      api.post<UserRow>('/users', {
        officer_id: officerId.trim(),
        full_name: fullName.trim(),
        email: email.trim() || null,
        role,
        branch_id: branchId || null,
      }),
    onSuccess: (created) => {
      void queryClient.invalidateQueries({ queryKey: ['users'] })
      setDrawerOpen(false)
      setOfficerId('')
      setFullName('')
      setEmail('')
      setBranchId('')
      if (created.temporary_password) {
        setTempPasswordInfo({
          officer_id: created.officer_id,
          password: created.temporary_password,
        })
      }
      toast.success('User created')
    },
    onError: (err) => {
      toast.error('Could not create user', err instanceof HttpError ? err.message : undefined)
    },
  })

  const toggleActiveMutation = useMutation({
    mutationFn: ({ id, active }: { id: string; active: boolean }) =>
      api.post(`/users/${id}/${active ? 'deactivate' : 'activate'}`),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['users'] })
      toast.success('User status updated')
    },
    onError: (err) => {
      toast.error('Action failed', err instanceof HttpError ? err.message : undefined)
    },
  })

  const resetPasswordMutation = useMutation({
    mutationFn: (u: UserRow) =>
      api.post<{ temporary_password: string }>(`/users/${u.id}/reset-password`),
    onSuccess: (res, u) => {
      setTempPasswordInfo({ officer_id: u.officer_id, password: res.temporary_password })
    },
    onError: (err) => {
      toast.error('Reset failed', err instanceof HttpError ? err.message : undefined)
    },
  })

  const revokeMutation = useMutation({
    mutationFn: (id: string) => api.post(`/users/${id}/revoke-sessions`),
    onSuccess: () => toast.success('All active sessions revoked'),
  })

  const columns: ColumnDef<UserRow>[] = [
    {
      key: 'officer_id',
      header: 'Officer ID',
      render: (r) => <span className="font-mono text-xs">{r.officer_id}</span>,
    },
    { key: 'full_name', header: 'Name', render: (r) => <span className="font-medium">{r.full_name}</span> },
    {
      key: 'role',
      header: 'Role',
      render: (r) => <Badge variant="accent">{r.role.replace('_', ' ')}</Badge>,
    },
    {
      key: 'is_active',
      header: 'Status',
      render: (r) => (
        <StatusBadge status={r.is_active ? 'done' : 'skipped'} label={r.is_active ? 'Active' : 'Inactive'} />
      ),
    },
    {
      key: 'totp',
      header: 'MFA',
      render: (r) => (r.totp_enabled ? <Badge variant="success">On</Badge> : <Badge>Off</Badge>),
    },
    {
      key: 'actions',
      header: 'Actions',
      render: (r) => (
        <div className="flex items-center gap-1" onClick={(e) => e.stopPropagation()}>
          <Button
            variant="ghost"
            size="sm"
            title="Reset password"
            aria-label={`Reset password for ${r.officer_id}`}
            onClick={() => resetPasswordMutation.mutate(r)}
          >
            <KeyRound className="h-3.5 w-3.5" aria-hidden="true" />
          </Button>
          <Button
            variant="ghost"
            size="sm"
            title="Revoke sessions"
            aria-label={`Revoke sessions for ${r.officer_id}`}
            onClick={() => revokeMutation.mutate(r.id)}
          >
            <ShieldOff className="h-3.5 w-3.5" aria-hidden="true" />
          </Button>
          <Button
            variant="ghost"
            size="sm"
            title={r.is_active ? 'Deactivate' : 'Activate'}
            aria-label={`${r.is_active ? 'Deactivate' : 'Activate'} ${r.officer_id}`}
            onClick={() => toggleActiveMutation.mutate({ id: r.id, active: r.is_active })}
          >
            {r.is_active ? (
              <UserX className="h-3.5 w-3.5 text-danger" aria-hidden="true" />
            ) : (
              <UserCheck className="h-3.5 w-3.5 text-success" aria-hidden="true" />
            )}
          </Button>
        </div>
      ),
    },
  ]

  return (
    <div>
      <PageHeader
        breadcrumb="Administration"
        title="Users"
        subtitle="Manage officer accounts, roles, and sessions."
        actions={
          <Button onClick={() => setDrawerOpen(true)}>
            <Plus className="h-4 w-4" aria-hidden="true" />
            <span>Add user</span>
          </Button>
        }
      />

      <div className="mb-4 flex flex-wrap items-end gap-3">
        <div className="w-64">
          <Input
            placeholder="Search name, ID, email…"
            value={q}
            onChange={(e) => {
              setQ(e.target.value)
              setPage(1)
            }}
          />
        </div>
        <div className="w-52">
          <Select
            options={ROLE_OPTIONS}
            placeholder="All roles"
            value={roleFilter}
            onChange={(e) => {
              setRoleFilter(e.target.value)
              setPage(1)
            }}
          />
        </div>
      </div>

      <DataTable
        columns={columns}
        rows={data?.items ?? []}
        rowKey={(r) => r.id}
        loading={isLoading}
        total={data?.total}
        page={page}
        pageSize={pageSize}
        onPageChange={setPage}
        onPageSizeChange={(s) => {
          setPageSize(s)
          setPage(1)
        }}
        emptyTitle="No users found"
        emptyDescription="Add an officer account or clear your filters."
      />

      <Drawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        title="Add user"
        footer={
          <>
            <Button variant="secondary" onClick={() => setDrawerOpen(false)}>
              Cancel
            </Button>
            <Button
              loading={createMutation.isPending}
              onClick={() => createMutation.mutate()}
              disabled={!officerId.trim() || !fullName.trim()}
            >
              Create user
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <Input
            label="Officer ID"
            required
            value={officerId}
            onChange={(e) => setOfficerId(e.target.value)}
            placeholder="OFF-204"
          />
          <Input
            label="Full name"
            required
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
          />
          <Input
            label="Email"
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
          <Select
            label="Role"
            required
            options={ROLE_OPTIONS}
            value={role}
            onChange={(e) => setRole(e.target.value)}
          />
          <Select
            label="Organisation unit"
            options={branchOptions}
            placeholder="Headquarters (no unit)"
            value={branchId}
            onChange={(e) => setBranchId(e.target.value)}
          />
          <p className="text-2xs text-text-2">
            A 16-character temporary password will be generated and shown once. The user must change it at first sign-in.
          </p>
        </div>
      </Drawer>

      <Dialog
        open={Boolean(tempPasswordInfo)}
        onClose={() => setTempPasswordInfo(null)}
        title="Temporary password"
        description={`Copy and share this one-time password for ${tempPasswordInfo?.officer_id ?? ''}. It will not be shown again.`}
        footer={
          <Button onClick={() => setTempPasswordInfo(null)}>Done</Button>
        }
      >
        {tempPasswordInfo && (
          <div className="flex items-center justify-between gap-2 rounded-sm border border-border bg-surface-2 px-3 py-2">
            <code className="font-mono text-sm text-text select-all">{tempPasswordInfo.password}</code>
            <Button
              variant="ghost"
              size="sm"
              aria-label="Copy password"
              onClick={() => {
                void navigator.clipboard.writeText(tempPasswordInfo.password)
                toast.success('Copied to clipboard')
              }}
            >
              <Copy className="h-4 w-4" aria-hidden="true" />
            </Button>
          </div>
        )}
      </Dialog>
    </div>
  )
}
