import { Navigate, Route, Routes } from 'react-router-dom'

import { AppShell } from '@/components/AppShell'
import { Toaster } from '@/components/ui/sonner'
import AdminAgentsPage from '@/pages/AdminAgentsPage'
import AdminConnectionsPage from '@/pages/AdminConnectionsPage'
import AdminDepartmentsPage from '@/pages/AdminDepartmentsPage'
import AdminUserDetailPage from '@/pages/AdminUserDetailPage'
import AdminUsersPage from '@/pages/AdminUsersPage'
import AgentPage from '@/pages/AgentPage'
import AdminAuditPage from '@/pages/AdminAuditPage'
import AdminUsagePage from '@/pages/AdminUsagePage'
import AdminHealthPage from '@/pages/AdminHealthPage'
import ApprovalsPage from '@/pages/ApprovalsPage'
import ComingSoonPage from '@/pages/ComingSoonPage'
import DepartmentPage from '@/pages/DepartmentPage'
import HomePage from '@/pages/HomePage'
import LoginPage from '@/pages/LoginPage'
import ProfilePage from '@/pages/ProfilePage'
import { RequireAdmin, RequireAuth } from '@/session/guards'

export default function App() {
  return (
    <>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route element={<RequireAuth><AppShell /></RequireAuth>}>
          <Route index element={<HomePage />} />
          <Route path="d/:dept" element={<DepartmentPage />} />
          <Route path="d/:dept/a/:agent" element={<AgentPage />} />
          <Route path="approvals" element={<ApprovalsPage />} />
          <Route path="runs" element={<ComingSoonPage titleKey="nav.runs" />} />
          <Route path="profile" element={<ProfilePage />} />
          <Route path="admin/users" element={<RequireAdmin><AdminUsersPage /></RequireAdmin>} />
          <Route path="admin/users/:id" element={<RequireAdmin><AdminUserDetailPage /></RequireAdmin>} />
          <Route path="admin/agents" element={<RequireAdmin><AdminAgentsPage /></RequireAdmin>} />
          <Route path="admin/connections" element={<RequireAdmin><AdminConnectionsPage /></RequireAdmin>} />
          <Route path="admin/audit" element={<RequireAdmin><AdminAuditPage /></RequireAdmin>} />
          <Route path="admin/health" element={<RequireAdmin><AdminHealthPage /></RequireAdmin>} />
          <Route path="admin/usage" element={<RequireAdmin><AdminUsagePage /></RequireAdmin>} />
          <Route path="admin/departments" element={<RequireAdmin><AdminDepartmentsPage /></RequireAdmin>} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
      <Toaster position="top-center" />
    </>
  )
}
