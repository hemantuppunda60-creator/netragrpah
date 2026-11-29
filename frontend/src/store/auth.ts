// Zustand auth store stub – implemented in M-1
import { create } from 'zustand'

interface AuthState {
  token: string | null
  user: null
  setToken: (token: string | null) => void
}

export const useAuthStore = create<AuthState>((set) => ({
  token: null,
  user: null,
  setToken: (token) => set({ token }),
}))
