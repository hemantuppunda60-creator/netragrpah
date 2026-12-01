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

        const eventInvalidations: Record<string, string[][]> = {
          'case.changed': [['dashboard'], ['cases'], ['case']],
          'case.updated': [['dashboard'], ['cases'], ['case']],
          'registry.changed': [['dashboard'], ['persons'], ['duplicates']],
          'person.updated': [['dashboard'], ['persons'], ['duplicates']],
          'alert.created': [['dashboard'], ['alerts']],
          'access.changed': [['dashboard'], ['access']],
          'evidence.changed': [['dashboard'], ['evidence'], ['cases'], ['case'], ['extraction']],
          'ingest.progress': [['evidence']],
          'ingest.done': [['dashboard'], ['evidence'], ['cases'], ['case'], ['extraction'], ['unresolved']],
          'ingest.failed': [['dashboard'], ['evidence'], ['cases'], ['case']],
          'analysis.started': [['cases'], ['case'], ['graph']],
          'analysis.done': [['dashboard'], ['cases'], ['case'], ['graph'], ['unresolved']],
          'import.progress': [['dashboard'], ['imports']],
          'import.done': [['dashboard'], ['imports'], ['persons']],
          'notification.created': [['dashboard'], ['notifications']],
        }
        for (const [evName, keys] of Object.entries(eventInvalidations)) {
          source.addEventListener(evName, () => {
            for (const key of keys) {
              void queryClient.invalidateQueries({ queryKey: key })
            }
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
