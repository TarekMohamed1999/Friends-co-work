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
  chat_ready?: boolean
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
  can_correct?: boolean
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
  page?: number | null
  /** A quantity a model read from a scan that the engineer must confirm. */
  needs_check?: boolean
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
export interface BreakdownLine {
  table: 'material_items' | 'labor_items' | 'subcontract_items' | 'equipment_items'
  item: string | null
  item_label: string
  qty_per_unit: number
  source: string
  unit?: string // the unit the model gave the quantity in (prompt t2-7)
  basis?: string // why the quantity is what it is: norm, arithmetic, waste (prompt t2-7)
  match?: string
  options?: { item: string; item_label: string }[]
  suggestion?: { item: string; item_label: string; reason: string } | null // a real ERP item the agent judged to be the same resource; the engineer accepts it
}
/** One proposed Work Item Template (T3, with T2's breakdown from day 4). */
export interface TitleLine {
  boq_item_no: string
  source_text: string
  template_name: string
  description: string
  uom: string | null
  category: string | null
  numbers: string[]
  problems: string[] // hard checks: the line cannot be approved until they are gone
  hints: string[]
  blocked: boolean
  duplicates: string[]
  decision: 'new' | 'reuse'
  existing_template: string | null
  approved: boolean
  style?: 'self' | 'subcontract' | ''
  breakdown: BreakdownLine[]
  references?: { id: string; title: string; doc_type: string }[] // Inventory documents the breakdown was based on: titles only
  breakdown_before?: BreakdownLine[] | null // the breakdown before the consistency reviewer changed it: Undo restores it
  consistency?: { cluster: string[]; changes: { action: 'add_from' | 'set_qty' | 'replace_with' | 'remove'; table?: string; item_label?: string; from?: string | number | null; to?: string | number | null; reason: string }[]; note: string; refused?: string[] } | null
}
export interface TitleOutput {
  answer: string
  lines: TitleLine[]
  warnings: { type: string; message: string }[]
}
export const isTitleOutput = (o: unknown): o is TitleOutput =>
  !!o && Array.isArray((o as TitleOutput).lines) && (o as TitleOutput).lines.length > 0 && 'template_name' in (o as TitleOutput).lines[0]

export interface Candidate { template: string; template_name: string; uom: string | null; score: number; reasons: string[] }
/** One BOQ line and the template T2 matched to it (or none). */
export interface MatchLine {
  boq_item_no: string
  description: string
  unit: string | null
  status: 'match' | 'chosen' | 'suggested' | 'check' | 'none'
  template: string | null
  template_name: string | null
  reason: string | null
  candidates: Candidate[]
  ambiguous: boolean
  problems: string[]
  needs_template: boolean
  quantity: number | null
  section: string
  part: string
  approved: boolean
}
/** What the breakdown engineer (T2) returns: matches, and a proposed template with its breakdown for each line with none. */
export interface MatchOutput {
  answer: string
  lines: MatchLine[]
  templates: TitleLine[]
  no_template: string[]
  material_gaps: string[]
  warnings: { type: string; message: string }[]
  style?: 'self' | 'subcontract' | ''
}
export const isMatchOutput = (o: unknown): o is MatchOutput =>
  !!o && Array.isArray((o as MatchOutput).templates) && Array.isArray((o as MatchOutput).lines) && Array.isArray((o as MatchOutput).no_template)

export interface ItemPrice {
  table: string
  item: string
  item_label: string
  uom: string | null
  lines: string[]
  basis: 'average' | 'last' | 'lowest' | 'manual'
  rate: number | null
  doc_count: number // how many documents the rate rests on; the documents themselves are never sent to the browser
  flags: string[]
  similar: { item: string; item_label: string } | null
  manual: boolean
}
export interface PricingOutput { answer: string; items: ItemPrice[]; base_currency: string; fx: Record<string, number>; max_age_days: number; warnings: string[]; written: boolean; note: string }
export const isPricingOutput = (o: unknown): o is PricingOutput => !!o && Array.isArray((o as PricingOutput).items) && 'base_currency' in (o as object)

export interface ErpItem { name: string; item_name: string | null; item_group: string | null; stock_uom: string | null }
export interface AddPlan {
  tender: string
  modified: string | null
  status: string | null
  add: { key: string; template: string; quantity: number; description: string; group: string | null }[]
  left_out: { key: string; reason: string }[]
  groups: { key: string; title: string }[]
}
export interface AddResult { added: { added?: string[]; skipped?: string[]; missing?: Record<string, string> }; left_out: { key: string; reason: string }[]; tender: string }

export interface RunMessage {
  role: 'user' | 'agent'
  kind: 'message' | 'correction' | 'question' | 'answer'
  content: string | null
  output_version: number | null
  created_at: string
}
export interface PushItem { key: string; title: string; uom: string | null; category: string | null; lines: number; reasons?: string[]; reuse?: string }
export interface PushPlan { create: PushItem[]; blocked: PushItem[]; done: PushItem[]; skipped: PushItem[] }
export interface PushResult {
  executed: { id: string; result_doctype: string | null; result_name: string | null }[]
  failed: { id: string; type: string; message: string } | null
  remaining: number
  plan: PushPlan
}
/** An agent's result: the common fields, and whatever lines it carries (BOQ lines from T1, template titles from T3). */
export type RunOutput = { answer?: string; facts?: Fact[]; not_found?: string[]; lines?: unknown[] } & Record<string, unknown>
export interface RunSnapshot {
  id: string
  status: RunStatus
  question?: RunQuestion | null // the open question, when the run is waiting for the user
  questions?: RunQuestion[]
  package?: { total: number; pending: number; executed: number; failed: number; superseded: number } | null
  version?: number | null
  versions?: { version: number; reason: string }[]
  messages?: RunMessage[]
  summary: string
  output: RunOutput | null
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

export interface PackageStep { agent: string; label: string; run_id: string | null; status: 'running' | 'done' | 'failed' | 'left_out' | 'skipped'; message: string | null }
export interface PackageOutput { answer: string; tender: string; steps: PackageStep[]; counts: Record<string, number>; warnings: { type: string; message: string }[] }
export const isPackageOutput = (o: unknown): o is PackageOutput => !!o && Array.isArray((o as PackageOutput).steps) && 'counts' in (o as object) && 'tender' in (o as object)

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  content: string | null
  status?: string
  error?: string | null
  run_id?: string | null
  runs?: { run_id: string; agent: string; name_en: string; name_ar: string; status: string }[]
}
export interface ChatConversation { id: string; title: string; messages: ChatMessage[] }

export interface InventoryDoc {
  id: string; title: string; doc_type: string; source: 'upload' | 'run'; status: 'queued' | 'indexing' | 'ready' | 'failed'; error: string | null; enabled: boolean
  filename: string | null; chunk_count: number; price_rows: number; notes: string; uploader: string | null; created_at: string | null
  supplier: string | null; currency: string | null; list_date: string | null; bad_rows: number
}
export interface InventoryList { documents: InventoryDoc[]; counts: Record<string, number>; types: string[]; enabled: boolean }
