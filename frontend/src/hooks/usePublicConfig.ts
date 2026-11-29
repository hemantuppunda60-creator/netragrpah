import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'
import { useAuthStore } from '../store/auth'

export interface PublicOptionItem {
  value: string
  label: string
  meta: Record<string, unknown>
}

export interface PublicCustomField {
  id: string
  key: string
  label: string
  field_type: 'text' | 'number' | 'date' | 'choice' | 'boolean'
  choices?: { value: string; label: string }[] | null
  is_required: boolean
  editable: boolean
}

export interface PublicConfigResponse {
  option_lists: Record<string, PublicOptionItem[]>
  custom_fields: {
    person: PublicCustomField[]
    case: PublicCustomField[]
  }
  relationship_types: PublicOptionItem[]
}

export function usePublicConfig() {
  const token = useAuthStore((s) => s.token)
  return useQuery({
    queryKey: ['config', 'public'],
    queryFn: () => api.get<PublicConfigResponse>('/config/public'),
    enabled: Boolean(token),
    staleTime: 60_000,
  })
}
