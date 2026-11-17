export type Language = 'en' | 'ar'

export interface Me {
  id: string
  erp_user: string
  full_name: string
  language: Language
  is_admin: boolean
  has_access: boolean
  pending_proposals?: number
  csrf?: string
}

export interface LoginResponse {
  csrf: string
  user: Me
}

export interface Department {
  slug: string
  name_en: string
  name_ar: string
  icon: string
  sort_order: number
}

export interface AgentCard {
  slug: string
  name_en: string
  name_ar: string
  description_en: string
  description_ar: string
  can_run: boolean
  can_approve: boolean
}

export interface DepartmentPage extends Department {
  agents: AgentCard[]
  chat_enabled: boolean
}

export interface AgentInputField {
  key: string
  type: 'text' | 'file'
  label_en: string
  label_ar: string
  required: boolean
  help_en?: string
  help_ar?: string
}

export interface AgentPage {
  slug: string
  name_en: string
  name_ar: string
  description_en: string
  description_ar: string
  department: Department
  can_run: boolean
  can_approve: boolean
  is_enabled: boolean
  inputs: AgentInputField[]
  limits: { max_mb: number; max_pages: number; types: string[] }
}

export interface AdminUser {
  id: string
  erp_user: string
  full_name: string
  language: string
  is_admin: boolean
  is_active: boolean
  monthly_budget_usd: number | null
  last_login_at: string | null
  department_count?: number
}

export interface Grant {
  agent: string
  can_run: boolean
  can_approve: boolean
}

export interface AdminUserDetail extends AdminUser {
  departments: string[]
  grants: Grant[]
}

export interface AdminDepartment extends Department {
  id: string
  is_active: boolean
  erp_department: string | null
  monthly_budget_usd: number | null
}

export type RunStatus = 'queued' | 'running' | 'awaiting_input' | 'awaiting_approval' | 'completed' | 'failed' | 'cancelled' | 'blocked' | 'superseded'
export const RUN_DONE: RunStatus[] = ['awaiting_approval', 'completed', 'failed', 'cancelled', 'blocked', 'superseded']

export interface Fact {
  label: string
  value: string
  confidence: number
  evidence: { source: string; page: number | null; cell: string | null; quote: string }
  evidence_verified: boolean | null
}
export interface RunProposal {
  id: string
  action: string
  doctype: string
  preview: { title?: string; fields?: { label: string; value: string }[] } | null
  status: string
  result_name?: string | null
  erp_error?: string | null
}
export interface Proposal extends RunProposal {
  run_id: string
  agent: string | null
  target_name: string | null
  result_doctype: string | null
  decision_note: string | null
  expires_at: string
  created_at: string
  decided_at: string | null
  erp_link: string | null
}
export interface RunQuestion {
  id: string
  seq: number
  question: string
  options: { label: string; value: string }[]
  allow_free_text: boolean
  status: 'open' | 'answered' | 'expired'
  answer: string | null
  expires_at: string | null
}
export interface BoqLine {
  boq_item_no: string
  item_no: string
  section: string
  part: string
  description: string
  parent_text: string
  unit_text: string | null
  uom: string | null
  quantity: number | null
  evidence: { source: string; cell: string; quote: string }
  qty_cell: string | null
  problems: string[]
}
/** What the BOQ parser (T1) returns: lines read by code, with the cells they came from. */
export interface BoqOutput {
  sheet: string
  lines: BoqLine[]
  sections: { part: string; title: string; lines: number }[]
  skipped: { row: number; kind: string; text: string }[]
  units: { text: string; uom: string | null; how: 'matched' | 'asked' | 'none'; lines: number }[]
  warnings: { type: string; message: string }[]
}
export interface RunSnapshot {
  id: string
  status: RunStatus
  question?: RunQuestion | null // the open question, when the run is waiting for the user
  questions?: RunQuestion[]
  summary: string
  output: { answer?: string; facts?: Fact[]; not_found?: string[] } & Partial<BoqOutput> | null
  error: { type: string; message: string } | null
  cost_usd: number
  model_id: string | null
  steps: { seq: number; kind: 'file_read' | 'model_call' | 'tool_call' | 'evidence_check' | 'other'; label: string; state: 'running' | 'done' | 'failed' }[]
  plan: { seq: number; title: string; state: 'todo' | 'doing' | 'done' | 'skipped'; note: string | null }[]
  proposals: RunProposal[]
}

export interface Connection {
  id: string
  name: string
  kind: 'openrouter' | 'openai_compatible'
  base_url: string
  key_last4: string
  has_key: boolean
  zdr_attested_at: string | null
  is_active: boolean
  is_default: boolean
  models: number
}
export interface ModelRow {
  model_id: string
  display_name: string
  price_in_per_mtok: number | null
  price_out_per_mtok: number | null
  context_length: number | null
}
export interface AdminAgentDetail {
  id: string
  slug: string
  department: string
  name_en: string
  name_ar: string
  is_enabled: boolean
  required_capabilities: string[]
  connection_id: string | null
  model_id: string | null
  timeout_s: number
  max_turns: number
  run_cost_cap_usd: number
}
