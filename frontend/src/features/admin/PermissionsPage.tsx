import * as React from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Lock } from 'lucide-react'
import { api, HttpError } from '../../api/client'
import { PageHeader } from '../../components/layout/AppShell'
import { Card } from '../../components/ui/Card'
import { Button } from '../../components/ui/Button'
import { ConfirmDialog } from '../../components/ui/Dialog'
import { Skeleton } from '../../components/common/Skeletons'
import { toast } from '../../store/toast'

interface PermissionsResponse {
  roles: string[]
  permissions: { key: string; group: string; description: string }[]
  matrix: Record<string, string[]>
}

export function PermissionsPage() {
  const queryClient = useQueryClient()
  const { data, isLoading } = useQuery({
    queryKey: ['config', 'permissions'],
    queryFn: () => api.get<PermissionsResponse>('/config/permissions'),
  })

  const [draft, setDraft] = React.useState<Record<string, Set<string>> | null>(null)
  const [confirmOpen, setConfirmOpen] = React.useState(false)

  React.useEffect(() => {
    if (data && !draft) {
      const m: Record<string, Set<string>> = {}
      for (const r of data.roles) {
        m[r] = new Set(data.matrix[r] ?? [])
      }
      setDraft(m)
    }
  }, [data, draft])

  const isLocked = (role: string, permKey: string) =>
    role === 'administrator' && permKey === 'admin.permissions'

  const toggleCell = (role: string, permKey: string) => {
    if (!draft || isLocked(role, permKey)) return
    setDraft((prev) => {
      if (!prev) return prev
      const nextSet = new Set(prev[role])
      if (nextSet.has(permKey)) nextSet.delete(permKey)
      else nextSet.add(permKey)
      return { ...prev, [role]: nextSet }
    })
  }

  const saveMutation = useMutation({
    mutationFn: () => {
      const matrix: Record<string, string[]> = {}
      if (draft) {
        for (const [role, set] of Object.entries(draft)) {
          matrix[role] = Array.from(set)
        }
      }
      return api.put('/config/permissions', { matrix })
    },
    onSuccess: () => {
      setConfirmOpen(false)
      void queryClient.invalidateQueries({ queryKey: ['config', 'permissions'] })
      toast.success('Permissions updated')
    },
    onError: (err) => {
      setConfirmOpen(false)
      toast.error('Failed to update permissions', err instanceof HttpError ? err.message : undefined)
    },
  })

  return (
    <div>
      <PageHeader
        breadcrumb="Administration"
        title="Permissions"
        subtitle="Configure role access. Changes take effect immediately without restarting."
        actions={
          <Button disabled={!draft} onClick={() => setConfirmOpen(true)}>
            Save changes
          </Button>
        }
      />

      {isLoading || !data || !draft ? (
        <Skeleton className="h-64 w-full" />
      ) : (
        <Card padding="none" className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-xs">
            <thead className="bg-surface-2 text-text-2">
              <tr className="border-b border-border">
                <th className="px-4 py-3 font-medium">Permission</th>
                {data.roles.map((r) => (
                  <th key={r} className="px-4 py-3 text-center font-medium capitalize">
                    {r.replace('_', ' ')}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {data.permissions.map((p) => (
                <tr key={p.key} className="hover:bg-surface-2">
                  <td className="px-4 py-2.5">
                    <p className="font-mono text-xs text-text">{p.key}</p>
                    <p className="text-2xs text-text-3">{p.description}</p>
                  </td>
                  {data.roles.map((role) => {
                    const checked = draft[role]?.has(p.key) ?? false
                    const locked = isLocked(role, p.key)
                    return (
                      <td key={role} className="px-4 py-2.5 text-center">
                        {locked ? (
                          <span
                            title="Protected permission"
                            className="inline-flex items-center justify-center text-text-3"
                          >
                            <Lock className="h-4 w-4" aria-hidden="true" />
                          </span>
                        ) : (
                          <input
                            type="checkbox"
                            aria-label={`${p.key} for ${role}`}
                            checked={checked}
                            onChange={() => toggleCell(role, p.key)}
                            className="h-4 w-4 rounded border-border-strong text-accent focus:ring-accent"
                          />
                        )}
                      </td>
                    )
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}

      <ConfirmDialog
        open={confirmOpen}
        onClose={() => setConfirmOpen(false)}
        onConfirm={() => saveMutation.mutate()}
        loading={saveMutation.isPending}
        title="Save permission matrix?"
        description="Updated permissions will apply immediately across all active sessions."
        confirmLabel="Save changes"
      />
    </div>
  )
}
