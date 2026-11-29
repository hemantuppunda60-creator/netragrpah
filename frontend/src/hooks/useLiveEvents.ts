import * as React from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { api } from '../api/client'
import { useAuthStore } from '../store/auth'
import { useLiveStore } from '../store/live'

export function useLiveEvents() {
  const queryClient = useQueryClient()
  const token = useAuthStore((s) => s.token)
  const setStatus = useLiveStore((s) => s.setStatus)

  React.useEffect(() => {
    if (!token) {
      setStatus('disconnected')
      return
    }

    let cancelled = false
    let source: EventSource | null = null
    let retryTimer: number | null = null
    let backoffMs = 1000

    const connect = async () => {
      if (cancelled) return
      try {
        const { ticket } = await api.post<{ ticket: string; expires_in: number }>('/stream/ticket')
        if (cancelled) return

        source = new EventSource(`/api/stream?ticket=${encodeURIComponent(ticket)}`)

        source.addEventListener('connected', () => {
          backoffMs = 1000
          setStatus('connected')
        })

        source.addEventListener('config.changed', (ev: MessageEvent) => {
          void queryClient.invalidateQueries({ queryKey: ['config'] })
          void queryClient.invalidateQueries({ queryKey: ['dashboard'] })
          try {
            const payload = JSON.parse(ev.data) as { scope?: string }
            if (payload.scope === 'permissions' || payload.scope === 'settings') {
              void useAuthStore.getState().refreshMe()
            }
          } catch {
            void useAuthStore.getState().refreshMe()
          }
        })

        source.addEventListener('audit.created', () => {
          void queryClient.invalidateQueries({ queryKey: ['audit'] })
          void queryClient.invalidateQueries({ queryKey: ['dashboard', 'widget', 'audit_recent'] })
        })

        const genericEvents = [
          'case.changed',
          'case.updated',
          'registry.changed',
          'person.updated',
          'alert.created',
          'access.changed',
          'evidence.changed',
          'ingest.done',
          'ingest.failed',
          'analysis.done',
          'import.progress',
          'import.done',
          'notification.created',
        ]
        for (const evName of genericEvents) {
          source.addEventListener(evName, () => {
            void queryClient.invalidateQueries({ queryKey: ['dashboard'] })
          })
        }

        source.onerror = () => {
          source?.close()
          source = null
          if (cancelled) return
          setStatus('reconnecting')
          const delay = backoffMs
          backoffMs = Math.min(30_000, backoffMs * 2)
          retryTimer = window.setTimeout(() => void connect(), delay)
        }
      } catch {
        if (cancelled) return
        setStatus('reconnecting')
        const delay = backoffMs
        backoffMs = Math.min(30_000, backoffMs * 2)
        retryTimer = window.setTimeout(() => void connect(), delay)
      }
    }

    void connect()

    return () => {
      cancelled = true
      if (retryTimer !== null) window.clearTimeout(retryTimer)
      source?.close()
      setStatus('disconnected')
    }
  }, [token, queryClient, setStatus])
}
