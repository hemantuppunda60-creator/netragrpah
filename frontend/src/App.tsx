import * as React from 'react'
import { BrowserRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import './lib/i18n'
import { useAuthStore } from './store/auth'
import { useThemeStore, applyThemeToDocument } from './store/theme'
import { Toaster } from './components/ui/Toast'
import { AppRoutes } from './routes'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      retry: 1,
    },
  },
})

export function App() {
  const bootstrap = useAuthStore((s) => s.bootstrap)
  const theme = useThemeStore((s) => s.theme)

  React.useEffect(() => {
    applyThemeToDocument(theme)
  }, [theme])

  React.useEffect(() => {
    void bootstrap()
  }, [bootstrap])

  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AppRoutes />
        <Toaster />
      </BrowserRouter>
    </QueryClientProvider>
  )
}

export default App
