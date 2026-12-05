import type { ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import { ArrowUpRight, Check, FolderPlus, Film, History, Scissors } from "lucide-react";
import { ago, api, fileName, type ActivityEvent, type Dashboard } from "../api";
import { Badge, Button, EmptyState, ErrorState, InlineError, PageHeader, Panel, Progress, Spinner } from "../ui";

export function DashboardPage() {
  const nav = useNavigate();
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["dashboard"],
    queryFn: () => api.get<Dashboard>("/dashboard"),
    refetchInterval: (q) => (q.state.data?.active_jobs.length ? 3000 : 15000),
  });
  const approve = useMutation({
    mutationFn: (id: string) => api.patch(`/candidates/${id}`, { status: "accepted" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["dashboard"] }),
  });
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorState error={q.error} retry={() => q.refetch()} />;
  const d = q.data!;
  const pendingApprovals = d.pending_approvals ?? [];

  return (
    <>
      <PageHeader title="Dashboard" subtitle="Everything here is read from your local projects."
        actions={<Button variant="primary" icon={<FolderPlus size={15} />} onClick={() => nav("/projects?new=1")}>New project</Button>} />
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6">
        <MetricLink to="/projects" label="Projects" value={d.counts.projects} />
        <MetricLink to="/projects" label="Source videos" value={d.counts.sources} />
        <MetricLink to="/projects" label="Clip candidates" value={d.counts.candidates} hint="Live proposals" />
        <MetricLink to="/renders" label="Pending approval" value={d.counts.pending_approval ?? pendingApprovals.length} accent />
        <MetricLink to="/projects" label="Approved clips" value={d.counts.accepted} hint={`${d.counts.reviewed} reviewed`} />
        <MetricLink to="/renders" label="Exports" value={d.counts.exports ?? "—"} hint={d.unavailable.exports ?? "Completed local renders"} />
      </div>

      <div className="mt-5 grid gap-5 xl:grid-cols-[minmax(0,1fr)_360px]">
        <div className="space-y-5">
          <Panel title="Approval pipeline" actions={<Link to="/renders" className="inline-flex items-center gap-1 text-[12px] text-muted hover:text-fg">Review exports <ArrowUpRight size={13} /></Link>} pad={false}>
            {approve.error && <div className="px-4 pt-3"><InlineError error={approve.error} /></div>}
            {pendingApprovals.length === 0 ? <div className="px-5 py-7 text-[13px] text-muted">No clip candidates are waiting for review. New proposals will appear here.</div> :
              <div className="grid gap-3 p-4 sm:grid-cols-2 2xl:grid-cols-3">{pendingApprovals.map((c) => <article key={c.id} className="group min-w-0 rounded-xl border border-line/80 bg-[#15121b]/75 p-4 transition-all duration-200 ease-out hover:-translate-y-0.5 hover:border-accent/30 hover:bg-[#1a1621]">
                <div className="flex items-start justify-between gap-3"><div className="min-w-0"><p className="truncate text-[11px] text-accent">{c.project_name}</p><h3 className="mt-1 line-clamp-2 min-h-10 text-[14px] font-medium">{c.topic || fileName(c.source_name) || "Clip candidate"}</h3></div><span className="shrink-0 rounded-full border border-line px-2 py-1 text-[10px] text-muted">#{c.rank}</span></div>
                <p className="mt-2 truncate text-[11px] text-faint">{fileName(c.source_name)} · {Math.round(c.score)} score</p>
                <div className="mt-4 flex flex-wrap items-center gap-2"><Button variant="primary" icon={<Check size={14} />} busy={approve.isPending && approve.variables === c.id} onClick={() => approve.mutate(c.id)}>Approve candidate</Button><Link to={`/projects/${c.project_id}/sources/${c.source_id}`} className="inline-flex h-8 items-center gap-1.5 rounded-md border border-line px-3 text-[12px] text-muted transition-colors hover:bg-hover hover:text-fg"><Scissors size={13} /> Edit / review</Link></div>
              </article>)}</div>}
          </Panel>
          <Panel title="Recent projects" pad={false}
                 actions={<Link to="/projects" className="text-[12px] text-muted hover:text-fg">All projects</Link>}>
            {d.recent_projects.length === 0 ? (
              <EmptyState icon={<FolderPlus size={22} />} title="No projects yet"
                          action={<Button variant="primary" onClick={() => nav("/projects?new=1")}>Create a project</Button>}>
                A project groups the footage for one campaign or batch.
              </EmptyState>
            ) : (
              <ul className="divide-y divide-line">
                {d.recent_projects.map((p) => (
                  <li key={p.id}>
                    <Link to={`/projects/${p.id}`} className="flex flex-wrap items-center gap-3 px-4 py-3 transition-colors hover:bg-hover/70">
                      <Film size={16} className="text-faint" />
                      <span className="min-w-0 flex-1 truncate">{p.name}</span>
                      <span className="tabular text-[11px] text-muted">{p.source_count} videos · {p.candidate_count} candidates · {p.accepted_count} approved</span>
                      {p.active_jobs > 0 && <Badge tone="accent">processing</Badge>}
                      <span className="w-20 text-right text-[12px] text-faint">{ago(p.last_activity_at)}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </Panel>

          <Panel title="Active jobs" pad={false}
                 actions={<Link to="/activity" className="text-[12px] text-muted hover:text-fg">Activity</Link>}>
            {d.active_jobs.length === 0 ? (
              <p className="px-4 py-4 text-[13px] text-muted">Nothing processing.</p>
            ) : (
              <ul className="divide-y divide-line">
                {d.active_jobs.map((j) => (
                  <li key={j.id} className="space-y-1.5 px-4 py-3">
                    <div className="flex items-center justify-between text-[13px]">
                      <span className="truncate">{fileName(j.source_name)} <span className="text-muted">· {j.type}</span></span>
                      <span className={j.status === "waiting" ? "text-info" : "text-muted"}>
                        {j.status === "waiting" ? "waiting for RAM" : j.step ?? j.status}
                      </span>
                    </div>
                    {j.status === "running" && <Progress value={j.progress} />}
                    {j.waiting_reason && <p className="text-[12px] text-info">{j.waiting_reason}</p>}
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </div>

          <Panel title="Recent activity" pad={false}>
          {d.recent_activity.length === 0 ? (
            <EmptyState icon={<History size={20} />} title="No activity yet" />
          ) : (
            <ul className="divide-y divide-line">
              {d.recent_activity.map((e) => <ActivityRow key={e.id} e={e} />)}
            </ul>
          )}
        </Panel>
      </div>
    </>
  );
}

function MetricLink({ to, label, value, hint, accent = false }: { to: string; label: string; value: ReactNode; hint?: string; accent?: boolean }) {
  return <Link to={to} title={hint} className={`group rounded-xl border px-4 py-3 transition-all duration-200 ease-out hover:-translate-y-0.5 hover:border-accent/35 ${accent ? "border-accent/25 bg-accent/[0.07]" : "border-line/80 bg-[#17141d]/80"}`}>
    <span className="block text-[11px] text-muted">{label}</span><span className={`tabular mt-1 block text-2xl font-semibold tracking-tight ${accent ? "text-accent" : "text-fg"}`}>{value}</span>
    <span className="mt-1 block truncate text-[10px] text-faint">{hint || "Open view"}</span>
  </Link>;
}

export function describe(e: ActivityEvent): string {
  const who = { human: "You", ai: "AI", heuristic: "Heuristic", system: "System" }[e.actor] ?? e.actor;
  const what = {
    candidates: "candidate", hook_options: "hook", source_videos: "video", transcripts: "transcript",
    human_reference_moments: "evaluation pick", clips: "clip", clip_revisions: "clip edit",
  }[e.entity_type] ?? e.entity_type;
  if (e.event_type === "registered") return `${who} imported a video`;
  if (e.event_type === "transcribed") return "Transcription finished";
  if (e.event_type === "discovered") return "Clip candidates ready";
  if (e.event_type === "created") return `${who} added a ${what}`;
  if (e.event_type === "revision_set") return `${who} saved a clip edit`;
  if (e.event_type === "ai_ranked") return "AI re-ranked a candidate";
  if (e.entity_type === "candidates" && e.changed.includes("status")) {
    const st = (e.after as any)?.status;
    return `${who} ${st === "accepted" ? "approved" : st === "rejected" ? "rejected" : st === "modified" ? "edited" : "updated"} a candidate`;
  }
  if (e.changed.some((c) => c.startsWith("adjusted_"))) return `${who} adjusted candidate times`;
  if (e.entity_type === "hook_options" && e.changed.includes("chosen")) return `${who} chose a hook`;
  return `${who} updated a ${what}`;
}

function ActivityRow({ e }: { e: ActivityEvent }) {
  const href = e.project_id && e.source_id ? `/projects/${e.project_id}/sources/${e.source_id}` : null;
  return <li className="px-4 py-2.5 transition-colors hover:bg-hover/40">
    {href ? <Link to={href} className="block">
      <div className="text-[13px]">{describe(e)}{e.source_name ? <span className="text-muted"> · {fileName(e.source_name)}</span> : null}</div>
      <div className="mt-0.5 flex justify-between gap-3 text-[12px] text-faint"><span className="truncate">{e.project_name ?? ""}</span><span className="shrink-0">{ago(e.created_at)}</span></div>
    </Link> : <div className="text-[13px]">{describe(e)}<span className="float-right text-[12px] text-faint">{ago(e.created_at)}</span></div>}
    {!!e.changed?.length && <details className="mt-1 text-[10px] text-faint">
      <summary className="w-fit cursor-pointer hover:text-muted">Details</summary>
      <pre className="mt-1 max-h-36 overflow-auto whitespace-pre-wrap rounded-md bg-black/20 p-2">{JSON.stringify({ fields: e.changed, before: e.before, after: e.after }, null, 2)}</pre>
    </details>}
  </li>;
}
