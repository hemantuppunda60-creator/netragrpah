import * as React from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Plus, Send, Trash2 } from 'lucide-react'
import { api } from '../../api/client'
import { Card } from '../../components/ui/Card'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'

interface ChatSessionItem {
  id: string
  title: string
  case_id: string | null
  created_at: string
}

interface ChatMessageItem {
  id: string
  role: 'user' | 'assistant'
  content: string
  citations: Array<{ type: string; id: string; label: string }>
  meta?: {
    intent?: string
    rows?: Array<Record<string, unknown>>
    follow_ups?: string[]
    generated_with?: string
  }
  created_at: string
}

export function AssistantPage() {
  const qc = useQueryClient()
  const [activeId, setActiveId] = React.useState<string | null>(null)
  const [input, setInput] = React.useState('')

  const sessionsQ = useQuery({
    queryKey: ['chat', 'sessions'],
    queryFn: () => api.get<{ items: ChatSessionItem[] }>('/chat/sessions'),
  })

  const suggestionsQ = useQuery({
    queryKey: ['chat', 'suggestions'],
    queryFn: () => api.get<{ items: string[] }>('/chat/suggestions'),
  })

  const messagesQ = useQuery({
    queryKey: ['chat', 'messages', activeId],
    queryFn: () => api.get<{ items: ChatMessageItem[] }>(`/chat/sessions/${activeId}/messages`),
    enabled: Boolean(activeId),
  })

  const createMut = useMutation({
    mutationFn: () => api.post<ChatSessionItem>('/chat/sessions', {}),
    onSuccess: (s) => {
      setActiveId(s.id)
      void qc.invalidateQueries({ queryKey: ['chat', 'sessions'] })
    },
  })

  const delMut = useMutation({
    mutationFn: (id: string) => api.delete(`/chat/sessions/${id}`),
    onSuccess: (_, id) => {
      if (activeId === id) setActiveId(null)
      void qc.invalidateQueries({ queryKey: ['chat', 'sessions'] })
    },
  })

  const sendMut = useMutation({
    mutationFn: async (text: string) => {
      let sid = activeId
      if (!sid) {
        const s = await api.post<ChatSessionItem>('/chat/sessions', {})
        sid = s.id
        setActiveId(sid)
      }
      return api.post(`/chat/sessions/${sid}/messages`, { content: text })
    },
    onSuccess: () => {
      setInput('')
      void qc.invalidateQueries({ queryKey: ['chat', 'sessions'] })
      void qc.invalidateQueries({ queryKey: ['chat', 'messages'] })
    },
  })

  const sessions = sessionsQ.data?.items ?? []
  const messages = messagesQ.data?.items ?? []
  const suggestions = suggestionsQ.data?.items ?? []

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-4">
      <Card className="p-3 space-y-3 lg:col-span-1">
        <div className="flex items-center justify-between">
          <h1 className="text-sm font-semibold text-text">Assistant</h1>
          <Button size="sm" onClick={() => createMut.mutate()}>
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
            <span>New</span>
          </Button>
        </div>
        <div className="space-y-1">
          {sessions.map((s) => (
            <div
              key={s.id}
              className={`flex items-center justify-between rounded px-2 py-1.5 text-xs ${
                activeId === s.id ? 'bg-accent/10 text-accent font-medium' : 'text-text-2 hover:bg-surface-2'
              }`}
            >
              <button
                type="button"
                className="truncate text-left flex-1"
                onClick={() => setActiveId(s.id)}
              >
                {s.title}
              </button>
              <button
                type="button"
                aria-label="Delete conversation"
                onClick={() => delMut.mutate(s.id)}
                className="ml-1 text-text-3 hover:text-danger"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </div>
          ))}
        </div>
      </Card>

      <Card className="p-4 flex flex-col justify-between min-h-[480px] lg:col-span-3 space-y-4">
        <div className="space-y-3 overflow-y-auto max-h-[420px]">
          {messages.length === 0 ? (
            <div className="py-12 text-center space-y-3">
              <p className="text-sm text-text-2">
                Ask about cases, people, connections and patterns you have access to.
              </p>
              <div className="flex flex-wrap justify-center gap-2">
                {suggestions.map((sg) => (
                  <Button
                    key={sg}
                    size="sm"
                    variant="secondary"
                    onClick={() => sendMut.mutate(sg)}
                  >
                    {sg}
                  </Button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((m) => (
              <div
                key={m.id}
                className={`rounded-md border p-3 text-xs space-y-2 ${
                  m.role === 'user'
                    ? 'border-accent/30 bg-accent/5 ml-8'
                    : 'border-border bg-surface-2 mr-8'
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-text">
                    {m.role === 'user' ? 'You' : 'Assistant'}
                  </span>
                  {m.role === 'assistant' && m.meta?.generated_with && (
                    <Badge variant={m.meta.generated_with === 'llm' ? 'accent' : 'neutral'}>
                      {m.meta.generated_with === 'llm' ? 'AI-assisted' : 'Rule-based'}
                    </Badge>
                  )}
                </div>
                <p className="text-text">{m.content}</p>
                {m.citations && m.citations.length > 0 && (
                  <div className="flex flex-wrap gap-1">
                    {m.citations.map((c, ci) => (
                      <Badge key={`${c.id}-${ci}`} variant="neutral">
                        {c.label}
                      </Badge>
                    ))}
                  </div>
                )}
              </div>
            ))
          )}
          {sendMut.isPending && (
            <div className="text-xs text-text-3">Thinking…</div>
          )}
        </div>

        <div className="space-y-2 border-t border-border pt-3">
          <form
            onSubmit={(e) => {
              e.preventDefault()
              if (input.trim()) sendMut.mutate(input.trim())
            }}
            className="flex gap-2"
          >
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              maxLength={1000}
              placeholder="Ask about cases, entities, timelines, or financial patterns…"
              className="flex-1 h-9 rounded-md border border-border bg-bg px-3 text-xs text-text"
            />
            <Button type="submit" size="sm" disabled={!input.trim() || sendMut.isPending}>
              <Send className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Send</span>
            </Button>
          </form>
          <p className="text-[11px] text-text-3">Based on your accessible cases only</p>
        </div>
      </Card>
    </div>
  )
}
