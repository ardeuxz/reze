// Thin typed client for the backend API (/api/v1). Errors carry the backend's {code, message, detail} shape.

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public detail?: unknown) {
    super(message);
  }
}

function apiError(status: number, statusText: string, data: any): ApiError {
  if (status === 405) {
    return new ApiError(status, "backend_out_of_date",
      "This Reze window is connected to an older backend. Close and reopen Reze to load the latest update.",
      data?.detail);
  }
  const detail = data?.detail;
  const message = data?.message ?? (typeof detail === "string" ? detail : statusText);
  return new ApiError(status, data?.code ?? "error", message, detail);
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const r = await fetch(`/api/v1${path}`, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = r.status === 204 ? null : await r.json().catch(() => null);
  if (!r.ok) throw apiError(r.status, r.statusText, data);
  return data as T;
}

async function uploadFile<T>(path: string, file: File): Promise<T> {
  const r = await fetch(`/api/v1${path}`, { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: file });
  const data = r.status === 204 ? null : await r.json().catch(() => null);
  if (!r.ok) throw apiError(r.status, r.statusText, data);
  return data as T;
}

export const api = {
  get: <T>(p: string) => call<T>("GET", p),
  post: <T>(p: string, b?: unknown) => call<T>("POST", p, b ?? {}),
  patch: <T>(p: string, b: unknown) => call<T>("PATCH", p, b),
  put: <T>(p: string, b: unknown) => call<T>("PUT", p, b),
  del: <T>(p: string) => call<T>("DELETE", p),
  upload: <T>(p: string, file: File) => uploadFile<T>(p, file),
};

export type Job = {
  id: string; type: string; status: "queued" | "running" | "waiting" | "done" | "failed" | "cancelled";
  step: string | null; progress: number; error: string | null; completed_steps: string[];
  priority: number; waiting_reason: string | null;
  step_seconds: Record<string, number>; peak_ram_mb: number | null; peak_vram_mb: number | null;
  result?: { workflow?: string; source_id?: string; message?: string; clips?: { clip_id: string; candidate_id: string;
    revision_id: string; render_id: string; rank: number; score: number; topic: string | null; status: string }[] } | null;
};

export type Source = {
  id: string; project_id: string; original_path: string; duration_s: number | null; width: number | null;
  display_name?: string;
  height: number | null; fps: number | null; language_mode: string; status: string; proxy_path: string | null;
  confirmed_category: string | null; rights_note: string | null; is_test_sample: boolean;
  category_suggestion?: { category: string; label: string; reason: string; requires_confirmation: boolean } | null;
  latest_job: Job | null; candidate_count: number;
};

export type Project = { id: string; name: string; platform_target: string; created_at: string; sources?: Source[] };

export type ClipRender = { id: string; clip_revision_id: string; kind: "draft" | "final"; status: string; created_at: string;
  duration_s: number | null; size_mb: number | null; error: string | null; exportable?: boolean;
  checks: Record<string, { ok: boolean; value?: unknown; expected?: unknown; severity?: string }> | null;
  job?: { status: string; step: string | null; progress: number; waiting_reason?: string | null } };
export type ClipRevision = { id: string; revision_no: number; edit_decisions: {
  source_id: string; transcript_id: string; start_s: number; end_s: number;
  crop: { mode: "face" | "center" | "manual" | "fit"; background?: "blur" | "black" | "white"; x_center: number | null; face_hit_rate: number | null };
  captions: { enabled: boolean; style: "word_pop" | "clean" | "background" | "outlined"; words_per_line: number; y: number; uppercase: boolean; font: string; size: number; highlight: string; avoid_burned_text: boolean };
  hook: { enabled: boolean; text: string | null; seconds: number };
  loudness_lufs: number;
}; hook_text: string | null; created_at: string };
export type Clip = { id: string; project_id: string; candidate_id: string; source_id: string;
  status?: string; project_name?: string; source_name?: string; clip_title?: string; candidate_status?: string | null;
  current_revision: ClipRevision; revisions: ClipRevision[]; renders: ClipRender[];
  compliance: { id: string; status: "pending" | "approved" | "needs_changes"; findings: { kind: string; text?: string; passed?: boolean | null; hash?: string }[] } | null };

export type Hook = { id: string; text: string; hook_type: string; source: string; score: number | null; chosen: boolean };
export type Evidence = { id: string; quote: string; role: "hook" | "payoff" | "context"; word_start_idx: number };

export type Candidate = {
  id: string; source_id: string; rank: number; target: "punchline" | "segment"; start_s: number; end_s: number;
  adjusted_start_s: number | null; adjusted_end_s: number | null; effective_start_s: number; effective_end_s: number;
  topic: string | null; structure: string | null; selection_rationale: string; score_total: number;
  confidence: number; strengths: string[]; weaknesses: string[]; feature_scores: Record<string, number>;
  status: "proposed" | "accepted" | "modified" | "rejected"; chosen_hook_id: string | null; scored_by: string;
  hooks: Hook[]; evidence: Evidence[];
};

export type AuditEvent = {
  id: string; entity_type: string; event_type: string; actor: string; actor_detail: string | null;
  before: Record<string, unknown> | null; after: Record<string, unknown> | null; reason: string | null;
  created_at: string;
};

export type Evaluation = {
  id: string; name: string; source_ids: string[]; picks_locked_at: string | null;
  moments?: { id: string; source_id: string; start_s: number; end_s: number; label: string | null;
              entered_before_ai_results: boolean }[];
};

export type ActivityEvent = AuditEvent & {
  entity_id: string; changed: string[]; source_id: string | null; source_name: string | null;
  project_id: string | null; project_name: string | null;
};

export type ProjectSummary = Project & {
  status: string; source_count: number; candidate_count: number; accepted_count: number; active_jobs: number;
  last_activity_at: string;
};

export type JobWithSource = Job & { target_id: string; source_name: string | null; created_at: string;
                                    started_at: string | null; finished_at: string | null; attempt: number };

export type Dashboard = {
  counts: { projects: number; sources: number; candidates: number; accepted: number; reviewed: number;
            pending_approval?: number;
            exports: number | null };
  unavailable: Record<string, string>;
  recent_projects: ProjectSummary[];
  active_jobs: JobWithSource[];
  recent_activity: ActivityEvent[];
  pending_approvals?: { id: string; project_id: string; project_name: string; source_id: string;
    source_name: string | null; rank: number; score: number; topic: string | null;
    start_s: number; end_s: number }[];
};

export type Metrics = {
  cpu_pct: number; backend_ram_mb: number | null;
  ram: { total_gb: number; used_gb: number; free_gb: number; pct: number };
  gpu: { name: string; util_pct: number | null; mem_used_mb: number | null; mem_total_mb: number | null;
         temp_c: number | null } | null;
};

export const fileName = (p: string | null | undefined) => (p ? p.split(/[\\/]/).pop() ?? p : "");

export function ago(iso: string | null | undefined): string {
  if (!iso) return "–";
  const s = (Date.now() - Date.parse(iso)) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return new Date(iso).toLocaleDateString();
}

export const fmt = (s: number | null | undefined) => {
  if (s == null) return "–";
  const m = Math.floor(s / 60);
  const sec = s - m * 60;
  return `${m}:${sec.toFixed(1).padStart(4, "0")}`;
};
