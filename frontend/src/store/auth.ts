import { create } from 'zustand'
import { api } from '../api/client'
import type { AuthUser, LoginResponse, MeResponse, PublicSettings } from '../api/types'

interface AuthState {
  token: string | null
  user: AuthUser | null
  permissions: string[]
  settings: PublicSettings
  initialized: boolean
  needsSetup: boolean | null

  setToken: (token: string | null) => void
  setAuth: (token: string, user: AuthUser, permissions: string[], settings?: PublicSettings) => void
  clearAuth: () => void
  hasPermission: (key: string) => boolean
  bootstrap: () => Promise<void>
  refreshMe: () => Promise<void>
  login: (payload: {
    branch_code?: string
    officer_id: string
    password: string
  }) => Promise<LoginResponse>
  verifyMfa: (mfaToken: string, code: string) => Promise<LoginResponse>
  logout: () => Promise<void>
}

export const useAuthStore = create<AuthState>((set, get) => ({
  token: null,
  user: null,
  permissions: [],
  settings: {},
  initialized: false,
  needsSetup: null,

  setToken: (token) => set({ token }),

  setAuth: (token, user, permissions, settings) =>
    set((state) => ({
      token,
      user,
      permissions,
      settings: settings ?? state.settings,
      initialized: true,
      needsSetup: false,
    })),

  clearAuth: () =>
    set({
      token: null,
      user: null,
      permissions: [],
    }),

  hasPermission: (key) => get().permissions.includes(key),

  bootstrap: async () => {
    try {
      const status = await api.get<{ needs_setup: boolean }>('/setup/status', { skipAuth: true })
      if (status.needs_setup) {
        set({ needsSetup: true, initialized: true, token: null, user: null, permissions: [] })
        return
      }
      set({ needsSetup: false })

      // Try silent refresh using HttpOnly cookie
      const refreshRes = await fetch('/api/auth/refresh', {
        method: 'POST',
        credentials: 'include',
        headers: { 'X-Requested-With': 'fetch' },
      })
      if (!refreshRes.ok) {
        set({ initialized: true, token: null, user: null, permissions: [] })
        return
      }
      const { access_token } = (await refreshRes.json()) as { access_token: string }
      set({ token: access_token })
      const me = await api.get<MeResponse>('/auth/me')
      set({
        user: me.user,
        permissions: me.permissions,
        settings: me.settings,
        initialized: true,
      })
    } catch {
      set({ initialized: true })
    }
  },

  refreshMe: async () => {
    try {
      if (!get().token) return
      const me = await api.get<MeResponse>('/auth/me')
      set({
        user: me.user,
        permissions: me.permissions,
        settings: me.settings,
      })
    } catch {
      // ignore
    }
  },

  login: async (payload) => {
    const res = await api.post<LoginResponse>('/auth/login', payload, { skipAuth: true })
    if (res.access_token && res.user) {
      const { permissions = [], settings = {}, ...userFields } = res.user
      set({
        token: res.access_token,
        user: userFields,
        permissions,
        settings,
        needsSetup: false,
        initialized: true,
      })
    }
    return res
  },

  verifyMfa: async (mfaToken, code) => {
    const res = await api.post<LoginResponse>(
      '/auth/mfa',
      { mfa_token: mfaToken, code },
      { skipAuth: true },
    )
    if (res.access_token && res.user) {
      const { permissions = [], settings = {}, ...userFields } = res.user
      set({
        token: res.access_token,
        user: userFields,
        permissions,
        settings,
        needsSetup: false,
        initialized: true,
      })
    }
    return res
  },

  logout: async () => {
    try {
      if (get().token) {
        await api.post('/auth/logout')
      }
    } catch {
      // ignore network error on logout
    } finally {
      set({ token: null, user: null, permissions: [] })
    }
  },
}))
