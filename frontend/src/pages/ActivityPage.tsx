import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pause, RotateCcw, Square, Zap } from "lucide-react";
import { ago, api, fileName, type JobWithSource, type Metrics } from "../api";
import { Badge, EmptyState, ErrorState, IconButton, PageHeader, Panel, Progress, Spinner, Stat, type Tone } from "../ui";

const TONE: Record<string, Tone> = { done: "ok", failed: "bad", cancelled: "neutral", running: "accent", queued: "neutral", waiting: "info" };
const ACTIVE = ["queued", "running", "waiting"];

export function ActivityPage() {
  const qc = useQueryClient();
  const [filter, setFilter] = useState<"all" | "active" | "failed">("all");
  const jobs = useQuery({ queryKey: ["jobs", "all"], queryFn: () => api.get<JobWithSource[]>("/jobs?limit=100"),
                          refetchInterval: (q) => (q.state.data?.some((j) => ACTIVE.includes(j.status)) ? 2000 : 10000) });
  const status = useQuery({ queryKey: ["status"], queryFn: () => api.get<any>("/system/status"), refetchInterval: 10000 });
  const act = useMutation({
    mutationFn: ({ id, what }: { id: string; what: string }) => api.post(`/jobs/${id}/${what}`),
    onSettled: () => qc.invalidateQueries({ queryKey: ["jobs"] }),
  });
  const list = (jobs.data ?? []).filter((j) => filter === "all" || (filter === "active" ? ACTIVE.includes(j.status) : j.status === "failed"));
  const current = jobs.data?.find((j) => j.status === "running") ?? jobs.data?.find((j) => j.status === "waiting");

  return (
    <>
      <PageHeader title="Activity" subtitle="What the agent is doing, and what it costs your machine." />
      <MetricsRow />

      <div className="mt-5 grid gap-5 lg:grid-cols-[minmax(0,1fr)_360px]">
        <div className="space-y-5">
          <Panel title="Current task">
            {!current ? <p className="text-[13px] text-muted">Idle. Nothing is processing.</p> : (
              <div className="space-y-2">
                <div className="flex items-center justify-between text-[13px]">
                  <span>{fileName(current.source_name)} <span className="text-muted">· {current.type}</span></span>
                  <Badge tone={TONE[current.status]}>{current.status === "waiting" ? "waiting for RAM" : current.step ?? current.status}</Badge>
                </div>
                {current.status === "running" ? <Progress value={current.progress} /> : <Progress value={0} />}
                <p className="text-[12px] text-muted">
                  {current.status === "waiting" ? current.waiting_reason
                    : `Steps done: ${current.completed_steps.join(" → ") || "none yet"}. Progress is measured per step${current.step === "transcribe" ? " and per audio chunk" : ""}.`}
                </p>
                {status.data && current.step === "transcribe" &&
                  <p className="text-[12px] text-faint">Engine: faster-whisper {status.data.whisper_model} ({status.data.whisper_compute}) on GPU</p>}
              </div>
            )}
          </Panel>

          <Panel title="Jobs" pad={false} actions={
            <div className="flex gap-1">{(["all", "active", "failed"] as const).map((f) => (
              <button key={f} onClick={() => setFilter(f)} className={`rounded-sm px-2 py-0.5 text-[12px] capitalize ${filter === f ? "bg-raised text-fg" : "text-muted hover:text-fg"}`}>{f}</button>
            ))}</div>}>
            {jobs.isLoading ? <Spinner /> : jobs.error ? <div className="p-4"><ErrorState error={jobs.error} /></div>
              : list.length === 0 ? <EmptyState title="No jobs here" /> : (
              <table className="w-full text-[13px]">
                <tbody className="divide-y divide-line">
                  {list.map((j) => (
                    <tr key={j.id} className="align-top">
                      <td className="px-4 py-2.5">
                        <div className="truncate">{fileName(j.source_name) || j.target_id.slice(0, 8)} <span className="text-muted">· {j.type}</span></div>
                        <div className="text-[12px] text-faint">
                          {ago(j.created_at)}{j.attempt > 1 ? ` · attempt ${j.attempt}` : ""}
                          {j.peak_ram_mb ? ` · peak RAM ${(j.peak_ram_mb / 1024).toFixed(1)} GB` : ""}
                          {j.peak_vram_mb ? ` · GPU ${(j.peak_vram_mb / 1024).toFixed(1)} GB` : ""}
                        </div>
                        {j.error && <div className="mt-0.5 text-[12px] text-bad">{j.error}</div>}
                        {j.waiting_reason && <div className="mt-0.5 text-[12px] text-info">{j.waiting_reason}</div>}
                        {j.status === "done" && Object.keys(j.step_seconds ?? {}).length > 0 &&
                          <div className="tabular mt-0.5 text-[12px] text-faint">{Object.entries(j.step_seconds).map(([k, v]) => `${k} ${v}s`).join(" · ")}</div>}
                      </td>
                      <td className="w-36 px-2 py-2.5"><Badge tone={TONE[j.status]}>{j.status === "waiting" ? "waiting" : j.status}</Badge>
                        {j.status === "running" && <span className="ml-1 text-[12px] text-muted">{j.step}</span>}</td>
                      <td className="w-28 px-2 py-1.5 text-right">
                        {ACTIVE.includes(j.status) && <IconButton label="Do first" onClick={() => act.mutate({ id: j.id, what: "prioritize" })}><Zap size={14} /></IconButton>}
                        {ACTIVE.includes(j.status) && <IconButton label="Cancel" onClick={() => act.mutate({ id: j.id, what: "cancel" })}><Square size={13} /></IconButton>}
                        {["failed", "cancelled"].includes(j.status) && <IconButton label="Retry from the last finished step" onClick={() => act.mutate({ id: j.id, what: "resume" })}><RotateCcw size={14} /></IconButton>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Panel>
        </div>

        <div className="space-y-5">
          <Panel title="Warnings">
            <Warnings s={status.data} />
          </Panel>
          <LogPanel />
        </div>
      </div>
    </>
  );
}

function MetricsRow() {
  const m = useQuery({ queryKey: ["metrics"], queryFn: () => api.get<Metrics>("/system/metrics"), refetchInterval: 3000 });
  if (!m.data) return <div className="grid grid-cols-4 gap-3">{[0, 1, 2, 3].map((i) => <Stat key={i} label="…" value="–" />)}</div>;
  const d = m.data;
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      <Stat label="CPU" value={`${Math.round(d.cpu_pct)}%`} />
      <Stat label="RAM in use" value={`${d.ram.used_gb} / ${d.ram.total_gb} GB`} hint={`${d.ram.free_gb} GB free`} />
      <Stat label="Agent RAM" value={d.backend_ram_mb ? `${(d.backend_ram_mb / 1024).toFixed(2)} GB` : "–"} hint="Backend process and its FFmpeg children" />
      <Stat label={d.gpu ? `GPU · ${d.gpu.name.replace("NVIDIA GeForce ", "")}` : "GPU"}
            value={d.gpu ? `${d.gpu.util_pct ?? "–"}% · ${((d.gpu.mem_used_mb ?? 0) / 1024).toFixed(1)} GB` : "not available"}
            hint={d.gpu?.temp_c != null ? `${d.gpu.temp_c} °C` : undefined} />
    </div>
  );
}

function Warnings({ s }: { s: any }) {
  if (!s) return <Spinner />;
  const w: string[] = [];
  if (!s.ffmpeg.ok) w.push(`FFmpeg: ${s.ffmpeg.problems.join(", ")}`);
  if (!s.ffmpeg.nvenc) w.push("NVENC not available: previews use the CPU encoder.");
  if (s.free_ram_gb < s.transcribe_min_free_ram_gb) w.push(`Only ${s.free_ram_gb} GB RAM free: transcription waits until ${s.transcribe_min_free_ram_gb} GB is free.`);
  else if (s.free_ram_gb < s.render_min_free_ram_gb) w.push(`${s.free_ram_gb} GB RAM free: transcription OK, renders would wait (need ${s.render_min_free_ram_gb} GB).`);
  if (s.disk_free_gb < 20) w.push(`Low disk space: ${s.disk_free_gb} GB free.`);
  if (s.queue.failed) w.push(`${s.queue.failed} failed job(s): see the list.`);
  return w.length ? <ul className="space-y-1.5 text-[13px] text-warn">{w.map((x) => <li key={x}>{x}</li>)}</ul>
    : <p className="text-[13px] text-muted">No warnings.</p>;
}

function LogPanel() {
  const [paused, setPaused] = useState(false);
  const q = useQuery({ queryKey: ["logs"], queryFn: () => api.get<{ path: string; lines: string[] }>("/system/logs?tail=150"),
                       refetchInterval: paused ? false : 5000, retry: false });
  return (
    <Panel title="Backend log" pad={false} actions={
      <IconButton label={paused ? "Resume auto-refresh" : "Pause auto-refresh"} onClick={() => setPaused(!paused)}>
        {paused ? <RotateCcw size={14} /> : <Pause size={14} />}</IconButton>}>
      {q.error ? <p className="p-4 text-[13px] text-muted">{(q.error as Error).message}</p> : (
        <pre className="max-h-[420px] overflow-auto p-3 font-mono text-[11px] leading-relaxed text-muted">
          {q.data?.lines.slice().reverse().join("\n") || "…"}
        </pre>
      )}
    </Panel>
  );
}
