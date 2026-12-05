import * as React from 'react'
import { Navigate, Outlet, Route, Routes, useLocation } from 'react-router-dom'
import { useAuthStore } from './store/auth'
import { AppShell } from './components/layout/AppShell'
import { LoginPage } from './features/auth/LoginPage'
import { SetupWizard } from './features/setup/SetupWizard'
import { DashboardPage } from './features/dashboard/DashboardPage'
import { UsersPage } from './features/admin/UsersPage'
import { OrgUnitsPage } from './features/admin/OrgUnitsPage'
import { ConfigPage } from './features/admin/ConfigPage'
import { PermissionsPage } from './features/admin/PermissionsPage'
import { DashboardsLayoutPage } from './features/admin/DashboardsLayoutPage'
import { AuditLogPage } from './features/admin/AuditLogPage'
import { PeopleListPage } from './features/registry/PeopleListPage'
import { PersonProfilePage } from './features/registry/PersonProfilePage'
import { DuplicatesPage } from './features/registry/DuplicatesPage'
import { CasesListPage } from './features/cases/CasesListPage'
import { CreateCasePage } from './features/cases/CreateCasePage'
import { CaseWorkspacePage } from './features/cases/CaseWorkspacePage'
import { AlertsPage } from './features/alerts/AlertsPage'
import { AccessRequestsPage } from './features/alerts/AccessRequestsPage'
import { TrendsPage } from './features/trends/TrendsPage'
import { AssistantPage } from './features/assistant/AssistantPage'
import { ImportWizardPage } from './features/imports/ImportWizardPage'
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
        <Route path="/" element={<DashboardPage />} />

        <Route
          path="/cases"
          element={
            <RequirePermission permission="case.read">
              <CasesListPage />
            </RequirePermission>
          }
        />
        <Route
          path="/cases/new"
          element={
            <RequirePermission permission="case.create">
              <CreateCasePage />
            </RequirePermission>
          }
        />
        <Route
          path="/cases/:caseCode"
          element={
            <RequirePermission permission="case.read">
              <CaseWorkspacePage />
            </RequirePermission>
          }
        />
        <Route
          path="/alerts"
          element={
            <RequirePermission permission="alerts.view">
              <AlertsPage />
            </RequirePermission>
          }
        />
        <Route
          path="/access-requests"
          element={
            <RequirePermission permission={['access.request', 'access.approve']}>
              <AccessRequestsPage />
            </RequirePermission>
          }
        />
        <Route
          path="/trends"
          element={
            <RequirePermission permission="trends.view">
              <TrendsPage />
            </RequirePermission>
          }
        />
        <Route
          path="/assistant"
          element={
            <RequirePermission permission="chat.use">
              <AssistantPage />
            </RequirePermission>
          }
        />

        <Route
          path="/registry"
          element={
            <RequirePermission permission="registry.read">
              <PeopleListPage />
            </RequirePermission>
          }
        />
        <Route
          path="/registry/duplicates"
          element={
            <RequirePermission permission="duplicates.review">
              <DuplicatesPage />
            </RequirePermission>
          }
        />
        <Route
          path="/registry/:personCode"
          element={
            <RequirePermission permission="registry.read">
              <PersonProfilePage />
            </RequirePermission>
          }
        />
        <Route
          path="/import"
          element={
            <RequirePermission permission={['registry.import', 'admin.import', 'evidence.upload']}>
              <ImportWizardPage />
            </RequirePermission>
          }
        />
        <Route
          path="/import/:jobId"
          element={
            <RequirePermission permission={['registry.import', 'admin.import']}>
              <ImportWizardPage />
            </RequirePermission>
          }
        />

        <Route
          path="/admin/users"
          element={
            <RequirePermission permission="admin.users">
              <UsersPage />
            </RequirePermission>
          }
        />
        <Route
          path="/admin/org"
          element={
            <RequirePermission permission="admin.org">
              <OrgUnitsPage />
            </RequirePermission>
          }
        />
        <Route
          path="/admin/config"
          element={
            <RequirePermission permission="admin.config">
              <ConfigPage />
            </RequirePermission>
          }
        />
        <Route
          path="/admin/permissions"
          element={
            <RequirePermission permission="admin.permissions">
              <PermissionsPage />
            </RequirePermission>
          }
        />
        <Route
          path="/admin/dashboards"
          element={
            <RequirePermission permission="admin.dashboards">
              <DashboardsLayoutPage />
            </RequirePermission>
          }
        />
        <Route
          path="/admin/audit"
          element={
            <RequirePermission permission="audit.view">
              <AuditLogPage />
            </RequirePermission>
          }
        />

        <Route path="/403" element={<ForbiddenPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  )
}
