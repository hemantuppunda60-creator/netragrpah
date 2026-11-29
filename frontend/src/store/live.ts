import { create } from 'zustand'
import type { LiveStatus } from '../components/layout/LiveIndicator'

interface LiveState {
  status: LiveStatus
  setStatus: (status: LiveStatus) => void
}

export const useLiveStore = create<LiveState>((set) => ({
  status: 'disconnected',
  setStatus: (status) => set({ status }),
}))
