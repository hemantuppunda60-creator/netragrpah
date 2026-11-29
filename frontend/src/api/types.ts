// Shared TypeScript types for API request/response models.

export interface ApiError {
  error: {
    code: string
    message: string
    details: Record<string, unknown>
  }
}

export interface Page<T> {
  total: number
  page: number
  page_size: number
  items: T[]
}

export type RoleCode =
  | 'station_operator'
  | 'investigating_officer'
  | 'crime_analyst'
  | 'administrator'

export type ThemePreference = 'light' | 'dark' | 'system'

export interface UserBranch {
  id: string
  name: string
  code: string
}

export interface UserPreferences {
  theme?: ThemePreference
  language?: string
  collapsed_widgets?: string[]
  sidebar_collapsed?: boolean
  table_density?: 'comfortable' | 'compact'
}

export interface AuthUser {
  id: string
  officer_id: string
  full_name: string
  role: RoleCode
  branch: UserBranch | null
  must_change_password: boolean
  preferences: UserPreferences
}

export interface PublicSettings {
  org_name?: string
  idle_timeout_minutes?: number
  default_language?: string
  default_timezone?: string
  photos_enabled?: boolean
  map_tile_url?: string
  map_center?: [number, number]
  map_zoom?: number
  llm_enabled?: boolean
  login_notice?: string
}

export interface LoginResponse {
  access_token?: string
  expires_in?: number
  user?: AuthUser & {
    permissions?: string[]
    settings?: PublicSettings
  }
  mfa_required?: boolean
  mfa_token?: string
}

export interface MeResponse {
  user: AuthUser
  permissions: string[]
  settings: PublicSettings
}

export interface SetupStatusResponse {
  needs_setup: boolean
}

export interface SetupCompleteRequest {
  setup_token: string
  org_name: string
  full_name: string
  officer_id: string
  email: string
  password: string
  timezone: string
}

export interface OrgUnitNode {
  id: string
  level: 'state' | 'district' | 'branch'
  parent_id: string | null
  name: string
  code: string
  address?: string | null
  is_active: boolean
  children: OrgUnitNode[]
}
