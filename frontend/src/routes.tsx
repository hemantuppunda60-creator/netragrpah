import * as React from 'react'
import { Navigate, Outlet, Route, Routes, useLocation } from 'react-router-dom'
import { useAuthStore } from './store/auth'
import { AppShell } from './components/layout/AppShell'
import { LoginPage } from './features/auth/LoginPage'
import { SetupWizard } from './features/setup/SetupWizard'
import { DashboardStubPage } from './pages/DashboardStub'
import { ForbiddenPage } from './pages/Forbidden'
import { NotFoundPage } from './pages/NotFound'
import { ComponentsPage } from './pages/dev/ComponentsPage'

function RequireAuth() {
  const { user, initialized, needsSetup } = useAuthStore()
  const location = useLocation()

  if (!initialized) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-bg text-text-2 text-sm">
        Loading…
      </div>
    )
  }

  if (needsSetup) {
    return <Navigate to="/setup" replace />
  }

  if (!user) {
    const next = encodeURIComponent(location.pathname + location.search)
    return <Navigate to={`/login?next=${next}`} replace />
  }

  return (
    <AppShell>
      <Outlet />
    </AppShell>
  )
}

export function RequirePermission({
  permission,
  children,
}: {
  permission: string | string[]
  children: React.ReactNode
}) {
  const { permissions } = useAuthStore()
  const allowed = Array.isArray(permission)
    ? permission.some((p) => permissions.includes(p))
    : permissions.includes(permission)

  if (!allowed) {
    return <ForbiddenPage />
  }
  return <>{children}</>
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/setup" element={<SetupWizard />} />
      <Route path="/login" element={<LoginPage />} />
      {import.meta.env.DEV && <Route path="/dev/components" element={<ComponentsPage />} />}

      <Route element={<RequireAuth />}>
        <Route path="/" element={<DashboardStubPage />} />
        <Route path="/403" element={<ForbiddenPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  )
}
