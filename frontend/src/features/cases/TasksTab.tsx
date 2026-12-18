import * as React from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, Clock, Plus } from 'lucide-react'
import { api, HttpError } from '../../api/client'
import { useAuthStore } from '../../store/auth'
import { toast } from '../../store/toast'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { Input } from '../../components/ui/Input'
import { EmptyState } from '../../components/common/EmptyState'

export interface CaseTaskItem {
  id: string
  case_id: string
  case_code?: string
  case_title?: string
  title: string
  description: string | null
  assigned_to: string
  assigned_to_name: string | null
  assigned_to_officer_id: string | null
  created_by: string
  created_by_name: string | null
  priority: 'low' | 'medium' | 'high' | 'urgent'
  status: 'To Do' | 'In Progress' | 'Testing' | 'Completed'
  due_date: string | null
  is_overdue: boolean
  approved_by: string | null
  approved_by_name: string | null
  completed_at: string | null
  created_at: string | null
}

interface AssignableUser {
  id: string
  officer_id: string
  full_name: string
  role: string
  has_case_access: boolean
}

const STATUS_BADGE: Record<CaseTaskItem['status'], 'neutral' | 'accent' | 'warning' | 'success'> = {
  'To Do': 'neutral',
  'In Progress': 'accent',
  Testing: 'warning',
  Completed: 'success',
}

const PRIORITY_BADGE: Record<CaseTaskItem['priority'], 'neutral' | 'accent' | 'warning' | 'danger'> = {
  low: 'neutral',
  medium: 'accent',
  high: 'warning',
  urgent: 'danger',
}

export function TasksTab({ caseId }: { caseId: string }) {
  const queryClient = useQueryClient()
  const user = useAuthStore((s) => s.user)
  const permissions = useAuthStore((s) => s.permissions)

  const canCreate = permissions.includes('task.create')
  const canUpdate = permissions.includes('task.update')
  const canApprove = permissions.includes('task.approve')

  const [title, setTitle] = React.useState('')
  const [description, setDescription] = React.useState('')
  const [assignedTo, setAssignedTo] = React.useState('')
  const [priority, setPriority] = React.useState<'low' | 'medium' | 'high' | 'urgent'>('medium')
  const [dueDate, setDueDate] = React.useState('')

  const tasksQuery = useQuery({
    queryKey: ['case', caseId, 'tasks'],
    queryFn: () =>
      api.get<{ items: CaseTaskItem[]; assignable_users: AssignableUser[] }>(
        `/cases/${caseId}/tasks`,
      ),
    enabled: Boolean(caseId),
  })

  const assignableUsers = React.useMemo(
    () => tasksQuery.data?.assignable_users ?? [],
    [tasksQuery.data?.assignable_users],
  )
  const items = tasksQuery.data?.items ?? []

  React.useEffect(() => {
    if (!assignedTo && assignableUsers.length > 0) {
      const preferred = assignableUsers.find((u) => u.has_case_access) ?? assignableUsers[0]
      if (preferred) setAssignedTo(preferred.id)
    }
  }, [assignedTo, assignableUsers])

  const createMut = useMutation({
    mutationFn: () =>
      api.post<CaseTaskItem>(`/cases/${caseId}/tasks`, {
        title: title.trim(),
        description: description.trim() || null,
        assigned_to: assignedTo,
        priority,
        due_date: dueDate || null,
      }),
    onSuccess: () => {
      setTitle('')
      setDescription('')
      setDueDate('')
      toast.success('Task assigned')
      void queryClient.invalidateQueries({ queryKey: ['case', caseId, 'tasks'] })
      void queryClient.invalidateQueries({ queryKey: ['dashboard'] })
    },
    onError: (err) => {
      toast.error(
        'Cannot assign task',
        err instanceof HttpError ? err.message : 'Check assignee access.',
      )
    },
  })

  const statusMut = useMutation({
    mutationFn: ({ taskId, status }: { taskId: string; status: CaseTaskItem['status'] }) =>
      api.patch<CaseTaskItem>(`/cases/${caseId}/tasks/${taskId}`, { status }),
    onSuccess: (updated) => {
      toast.success(`Task marked ${updated.status}`)
      void queryClient.invalidateQueries({ queryKey: ['case', caseId, 'tasks'] })
      void queryClient.invalidateQueries({ queryKey: ['dashboard'] })
    },
    onError: (err) => {
      toast.error('Failed to update task', err instanceof HttpError ? err.message : undefined)
    },
  })

  return (
    <div className="space-y-4">
      {canCreate && (
        <Card className="p-4 space-y-3">
          <div className="flex items-center gap-2 text-sm font-semibold text-text">
            <Plus className="h-4 w-4 text-accent" aria-hidden="true" />
            Assign new task
          </div>
          <form
            onSubmit={(e) => {
              e.preventDefault()
              if (title.trim() && assignedTo) createMut.mutate()
            }}
            className="grid grid-cols-1 gap-3 md:grid-cols-4"
          >
            <div className="md:col-span-2">
              <label className="mb-1 block text-xs font-medium text-text-2">Task title</label>
              <Input
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="e.g. Check call records"
                required
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-text-2">Assignee</label>
              <select
                value={assignedTo}
                onChange={(e) => setAssignedTo(e.target.value)}
                className="w-full rounded-md border border-border bg-surface px-3 py-2 text-sm text-text"
                required
              >
                {assignableUsers.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.full_name} ({u.officer_id})
                    {!u.has_case_access ? ' — no case access' : ''}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-text-2">Priority</label>
              <select
                value={priority}
                onChange={(e) =>
                  setPriority(e.target.value as 'low' | 'medium' | 'high' | 'urgent')
                }
                className="w-full rounded-md border border-border bg-surface px-3 py-2 text-sm text-text"
              >
                <option value="low">Low</option>
                <option value="medium">Medium</option>
                <option value="high">High</option>
                <option value="urgent">Urgent</option>
              </select>
            </div>
            <div className="md:col-span-3">
              <label className="mb-1 block text-xs font-medium text-text-2">Description</label>
              <Input
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Instructions or specific numbers/accounts to verify..."
              />
            </div>
            <div className="flex items-end gap-2">
              <div className="flex-1">
                <label className="mb-1 block text-xs font-medium text-text-2">Due date</label>
                <Input
                  type="date"
                  value={dueDate}
                  onChange={(e) => setDueDate(e.target.value)}
                />
              </div>
              <Button type="submit" disabled={createMut.isPending || !title.trim() || !assignedTo}>
                {createMut.isPending ? 'Assigning…' : 'Assign'}
              </Button>
            </div>
          </form>
        </Card>
      )}

      {items.length === 0 ? (
        <EmptyState
          title="No tasks yet"
          description="Tasks assigned to team members on this case will appear here."
        />
      ) : (
        <div className="space-y-2.5">
          {items.map((t) => {
            const isAssignee = user?.id === t.assigned_to
            const canMove = (isAssignee && canUpdate) || canCreate
            return (
              <Card key={t.id} className="p-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-semibold text-text">{t.title}</span>
                      <Badge variant={STATUS_BADGE[t.status]}>{t.status}</Badge>
                      <Badge variant={PRIORITY_BADGE[t.priority]}>{t.priority}</Badge>
                      {t.is_overdue && (
                        <Badge variant="danger">
                          <Clock className="mr-1 inline h-3 w-3" aria-hidden="true" />
                          Overdue
                        </Badge>
                      )}
                    </div>
                    {t.description && <p className="text-xs text-text-2">{t.description}</p>}
                    <div className="text-xs text-text-3">
                      Assigned to{' '}
                      <span className="font-medium text-text-2">
                        {t.assigned_to_name} ({t.assigned_to_officer_id})
                      </span>
                      {t.due_date ? ` · Due ${t.due_date}` : ''}
                      {t.approved_by_name ? ` · Approved by ${t.approved_by_name}` : ''}
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    {t.status === 'To Do' && canMove && (
                      <Button
                        size="sm"
                        variant="secondary"
                        disabled={statusMut.isPending}
                        onClick={() => statusMut.mutate({ taskId: t.id, status: 'In Progress' })}
                      >
                        Start (In Progress)
                      </Button>
                    )}
                    {t.status === 'In Progress' && canMove && (
                      <Button
                        size="sm"
                        variant="secondary"
                        disabled={statusMut.isPending}
                        onClick={() => statusMut.mutate({ taskId: t.id, status: 'Testing' })}
                      >
                        Send to Testing
                      </Button>
                    )}
                    {t.status === 'Testing' && canApprove && (
                      <>
                        <Button
                          size="sm"
                          disabled={statusMut.isPending}
                          onClick={() => statusMut.mutate({ taskId: t.id, status: 'Completed' })}
                        >
                          <CheckCircle2 className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
                          Approve Completed
                        </Button>
                        <Button
                          size="sm"
                          variant="ghost"
                          disabled={statusMut.isPending}
                          onClick={() => statusMut.mutate({ taskId: t.id, status: 'In Progress' })}
                        >
                          Return
                        </Button>
                      </>
                    )}
                  </div>
                </div>
              </Card>
            )
          })}
        </div>
      )}
    </div>
  )
}
