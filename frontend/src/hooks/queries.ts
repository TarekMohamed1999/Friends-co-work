import { useQuery } from '@tanstack/react-query'

import { api, ApiError, V1 } from '@/api/client'
import type { AdminAgentDetail, AdminDepartment, Connection, ModelRow, AdminUser, AdminUserDetail, AgentPage, Department, DepartmentPage, Proposal } from '@/api/types'

// Permission and validation errors do not change on retry.
export const noRetry4xx = (count: number, error: unknown) => !(error instanceof ApiError && error.status < 500) && count < 2

export const useDepartments = () => useQuery({ queryKey: ['departments'], queryFn: () => api.get<Department[]>(`${V1}/departments`), retry: noRetry4xx })

export const useDepartmentPage = (slug: string) =>
  useQuery({ queryKey: ['department', slug], queryFn: () => api.get<DepartmentPage>(`${V1}/departments/${slug}`), retry: noRetry4xx })

export const useAgentPage = (slug: string) =>
  useQuery({ queryKey: ['agent', slug], queryFn: () => api.get<AgentPage>(`${V1}/agents/${slug}`), retry: noRetry4xx })

export const useAdminUsers = () => useQuery({ queryKey: ['admin', 'users'], queryFn: () => api.get<AdminUser[]>(`${V1}/admin/users`), retry: noRetry4xx })

export const useAdminUser = (id: string) =>
  useQuery({ queryKey: ['admin', 'user', id], queryFn: () => api.get<AdminUserDetail>(`${V1}/admin/users/${id}`), retry: noRetry4xx })

export const useAdminDepartments = () =>
  useQuery({ queryKey: ['admin', 'departments'], queryFn: () => api.get<AdminDepartment[]>(`${V1}/admin/departments`), retry: noRetry4xx })

export interface AdminAgent {
  id: string
  slug: string
  name_en: string
  name_ar: string
  department: string
  is_enabled: boolean
  model_id: string | null
}
export const useAdminAgents = () => useQuery({ queryKey: ['admin', 'agents'], queryFn: () => api.get<AdminAgent[]>(`${V1}/admin/agents`), retry: noRetry4xx })

export const useConnections = () => useQuery({ queryKey: ['admin', 'connections'], queryFn: () => api.get<Connection[]>(`${V1}/admin/connections`), retry: noRetry4xx })
export const useAdminAgent = (id: string | null) =>
  useQuery({ queryKey: ['admin', 'agent', id], queryFn: () => api.get<AdminAgentDetail>(`${V1}/admin/agents/${id}`), enabled: !!id, retry: noRetry4xx })
export const usePickableModels = (connectionId: string | null, capabilities: string[]) =>
  useQuery({
    queryKey: ['admin', 'models', connectionId, capabilities.join(',')],
    queryFn: () => api.get<ModelRow[]>(`${V1}/admin/connections/${connectionId}/models?capabilities=${capabilities.join(',')}`),
    enabled: !!connectionId,
    retry: noRetry4xx,
  })

export interface RunRow { id: string; agent: string; agent_name_en: string; agent_name_ar: string; status: string; summary: string | null; created_at: string; cost_usd: number }
export const useDepartmentRuns = (department: string) =>
  useQuery({ queryKey: ['runs', department], queryFn: () => api.get<RunRow[]>(`${V1}/runs?department=${encodeURIComponent(department)}`), retry: noRetry4xx, refetchInterval: 15_000 })

export const useProposals = (status?: string) =>
  useQuery({ queryKey: ['proposals', status ?? 'all'], queryFn: () => api.get<Proposal[]>(`${V1}/proposals${status ? `?status=${status}` : ''}`), retry: noRetry4xx, refetchInterval: 60_000 })

export interface UsageRow { key: string; calls: number; input_tokens: number; output_tokens: number; cost_usd: number; cost_egp: number; name_en?: string; name_ar?: string }
export interface UsageReport { group_by: string; from: string; to: string; rows: UsageRow[]; total: { calls: number; cost_usd: number; cost_egp: number } }
export interface UsageFilters { agent?: string; model?: string }
const usageQs = (f: UsageFilters) => `${f.agent ? `&agent=${encodeURIComponent(f.agent)}` : ''}${f.model ? `&model=${encodeURIComponent(f.model)}` : ''}`
export const useUsage = (groupBy: string, from: string, to: string, filters: UsageFilters = {}) =>
  useQuery({ queryKey: ['admin', 'usage', groupBy, from, to, filters.agent ?? '', filters.model ?? ''], queryFn: () => api.get<UsageReport>(`${V1}/admin/usage?group_by=${groupBy}&from=${from}&to=${to}${usageQs(filters)}`), retry: noRetry4xx })

export interface UsageTaskRow {
  id: string; summary: string; status: string; started_at: string | null; parent_run_id: string | null
  agent: string; agent_name_en: string; agent_name_ar: string; department: string; user: string
  calls: number; input_tokens: number; output_tokens: number; cost_usd: number; cost_egp: number; models: string[]; duration_ms: number | null
}
export interface UsageTasks { rows: UsageTaskRow[]; limit: number; offset: number; total: { tasks: number; calls: number; cost_usd: number; cost_egp: number; duration_ms: number } }
export type TaskSort = 'cost' | 'date' | 'time'
export const useUsageTasks = (from: string, to: string, sort: TaskSort, limit: number, filters: UsageFilters = {}) =>
  useQuery({ queryKey: ['admin', 'usage-tasks', from, to, sort, limit, filters.agent ?? '', filters.model ?? ''], queryFn: () => api.get<UsageTasks>(`${V1}/admin/usage/tasks?from=${from}&to=${to}&sort=${sort}&limit=${limit}${usageQs(filters)}`), retry: noRetry4xx })

export interface BudgetStatus { scope: 'agent' | 'department' | 'user'; id: string; name: string; limit_usd: number; spent_usd: number; pct: number; state: 'ok' | 'alert' | 'blocked' }
export const useBudgets = (enabled: boolean) =>
  useQuery({ queryKey: ['admin', 'budgets'], queryFn: () => api.get<BudgetStatus[]>(`${V1}/admin/budgets`), enabled, retry: noRetry4xx, refetchInterval: 120_000 })

export interface AuditRun { id: string; agent: string; user: string; status: string; error_type: string | null; model_id: string | null; cost_usd: number; latency_ms: number | null; created_at: string; zdr_enforced: boolean | null; feedback: string[] }
export const useAuditRuns = (agent: string, status: string) =>
  useQuery({ queryKey: ['admin', 'audit', 'runs', agent, status], queryFn: () => api.get<AuditRun[]>(`${V1}/admin/audit/runs?${new URLSearchParams({ ...(agent && { agent }), ...(status && { status }) })}`), retry: noRetry4xx })
export interface AuditCall { seq: number; model_id: string; provider: string | null; input_tokens: number; output_tokens: number; cost_usd: number; latency_ms: number | null; http_status: number | null; finish_reason: string | null; zdr_enforced: boolean; purged: boolean; request: unknown; response: unknown }
export const useAuditCalls = (runId: string | null) =>
  useQuery({ queryKey: ['admin', 'audit', 'calls', runId], queryFn: () => api.get<AuditCall[]>(`${V1}/admin/audit/runs/${runId}/calls`), enabled: !!runId, retry: noRetry4xx })
export interface AuditEventRow { id: string; at: string; event: string; actor: string | null; object_type: string | null; object_id: string | null; after: unknown }
export const useAuditEvents = (event: string) =>
  useQuery({ queryKey: ['admin', 'audit', 'events', event], queryFn: () => api.get<AuditEventRow[]>(`${V1}/admin/audit/events${event ? `?event=${encodeURIComponent(event)}` : ''}`), retry: noRetry4xx })
export interface QualityRow { agent: string; model_id: string | null; runs: number; flagged: number; flag_rate: number | null; proposals_decided: number; rejected: number; rejection_rate: number | null }
export const useQuality = () =>
  useQuery({ queryKey: ['admin', 'quality'], queryFn: () => api.get<{ rows: QualityRow[] }>(`${V1}/admin/quality`), retry: noRetry4xx })

export interface SystemHealth {
  checks: Record<'database' | 'redis' | 'worker' | 'erp' | 'provider', string>
  alerts: Array<'worker_missing' | 'erp_down' | 'provider_down' | 'provider_errors'>
  queue_depth: number | null
  worker_heartbeat_age_s: number | null
  provider_errors_last_hour: { calls: number; failed: number; rate: number }
  memory: { total_bytes: number; available_bytes: number } | null
  disk: { total_bytes: number; free_bytes: number } | null
}
export const useHealth = (enabled = true) =>
  useQuery({ queryKey: ['admin', 'health'], queryFn: () => api.get<SystemHealth>(`${V1}/admin/health`), enabled, retry: noRetry4xx, refetchInterval: 60_000 })

export const useAdminSettings = () => useQuery({ queryKey: ['admin', 'settings'], queryFn: () => api.get<Record<string, unknown>>(`${V1}/admin/settings`), retry: noRetry4xx })
