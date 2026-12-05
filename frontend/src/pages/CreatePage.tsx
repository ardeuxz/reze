import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Download, Link2, Package, Pencil, RotateCcw, Sparkles, Square, Wand2 } from "lucide-react";
import { api, type Project, type Source } from "../api";
import { Badge, Button, ConfirmDialog, EmptyState, InlineError, Panel, Progress, VideoDropzone, inputCls } from "../ui";

type ClipRow = { clip_id: string; render_id: string; kind: "draft" | "final"; status: string; error: string | null;
  hook: string | null; topic: string | null; score: number | null; why: string | null; duration_s: number;
  approved: boolean; warnings: string[]; exportable: boolean; needs_approval: boolean;
  file_url: string | null; export_url: string | null };
type Run = { id: string; type: string; status: string; stage: string; progress: number | null; error: string | null;
  created_at: string; title: string; url: string | null; source_id: string | null; niche: string | null;
  niche_label: string | null; message: string | null; clips: ClipRow[]; campaign: string | null; campaign_checks: string[]; logo_conflict?: string | null };
type Niche = { id: string; label: string };

const ACTIVE = ["queued", "running", "waiting"];

/** Home: paste a link or drop a video, Reze finds the moments, edits them for the niche and renders them. */
export const QUOTED = /^\s*["“].*["”]\s*$/; // a brief's word-for-word on-screen line: Reze uses it as the hook, it is not a check
export const FRAMES = [["fill", "Fill vertical"], ["black", "Keep frame · black"], ["white", "Keep frame · white"],
  ["blur", "Keep frame · blurred"]] as const;

export function CreatePage() {
  const qc = useQueryClient();
  const [url, setUrl] = useState("");
  const [clips, setClips] = useState(5);
  const [niche, setNiche] = useState("auto");
  const [quality, setQuality] = useState<"final" | "draft">("final");
  const [frame, setFrame] = useState<"fill" | "blur" | "black" | "white">("fill");
  const framing = frame === "fill" ? "fill" : "fit", background = frame === "fill" ? "blur" : frame;
  const [projectId, setProjectId] = useState("");  // "" = the general Autopilot project (no campaign rules)
  const projects = useQuery({ queryKey: ["projects"], queryFn: () => api.get<Project[]>("/projects") });
  const niches = useQuery({ queryKey: ["niches"], queryFn: () => api.get<Niche[]>("/autopilot/niches"), staleTime: Infinity });
  const runs = useQuery({ queryKey: ["autopilot-runs"], queryFn: () => api.get<Run[]>("/autopilot/runs"),
    refetchInterval: (q) => (q.state.data?.some((r) => ACTIVE.includes(r.status)) ? 2000 : 15000) });
  const options = { clips, niche, quality, framing, background, ...(projectId ? { project_id: projectId } : {}) };
  const refresh = () => qc.invalidateQueries({ queryKey: ["autopilot-runs"] });
  const fromLink = useMutation({ mutationFn: () => api.post("/autopilot", { url: url.trim(), ...options }),
    onSuccess: () => { setUrl(""); refresh(); } });
  const fromFile = useMutation({ mutationFn: async (file: File) => {
    const project = projectId ? { id: projectId } : await api.post<{ id: string }>("/autopilot/project");
    const src = await api.upload<Source>(`/projects/${project.id}/sources/upload?filename=${encodeURIComponent(file.name)}&analyze=false`, file);
    return api.post("/autopilot", { source_id: src.id, ...options });
  }, onSuccess: refresh });
  const busy = fromLink.isPending || fromFile.isPending;

  return <>
    <section className="glass mx-auto mb-8 max-w-3xl rounded-3xl p-6 sm:p-8">
      <div className="mb-5 flex items-center gap-3">
        <img src="/api/v1/mascot/icon.png" alt="" className="h-12 w-12 rounded-2xl border border-white/10 bg-black/20 object-contain" />
        <div>
          <h1 className="font-serif text-[26px] font-medium tracking-tight">What should Reze clip?</h1>
          <p className="text-[13px] text-muted">Paste a link or drop a video. Reze finds the strongest moments, edits them for the niche, and renders vertical clips.</p>
        </div>
      </div>
      <form className="flex gap-2 max-[560px]:flex-col" onSubmit={(e) => { e.preventDefault(); if (url.trim() && !busy) fromLink.mutate(); }}>
        <label className="relative min-w-0 flex-1">
          <span className="sr-only">Video link</span>
          <Link2 size={16} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-faint" />
          <input className={`${inputCls} h-11 w-full pl-9 text-[14px]`} value={url} onChange={(e) => setUrl(e.target.value)}
            placeholder="https://www.youtube.com/watch?v=…  (YouTube, TikTok, Twitch, Vimeo, X or a direct video file)" />
        </label>
        <Button type="submit" variant="primary" className="h-11 px-5 text-[14px]" icon={<Sparkles size={16} />}
          busy={fromLink.isPending} disabled={!url.trim() || fromFile.isPending}>Clip it</Button>
      </form>
      <div className="mt-3 flex flex-wrap items-center gap-2 text-[12px] text-muted">
        <label className="flex items-center gap-1.5">Clips
          <select className={inputCls} value={clips} onChange={(e) => setClips(Number(e.target.value))}>
            {[3, 5, 8, 10].map((n) => <option key={n} value={n}>{n}</option>)}</select></label>
        <label className="flex items-center gap-1.5">Niche
          <select className={inputCls} value={niche} onChange={(e) => setNiche(e.target.value)}>
            <option value="auto">Auto-detect</option>
            {niches.data?.map((n) => <option key={n.id} value={n.id}>{n.label}</option>)}</select></label>
        <label className="flex items-center gap-1.5">Output
          <select className={inputCls} value={quality} onChange={(e) => setQuality(e.target.value as "final" | "draft")}>
            <option value="final">Ready to post (1080p)</option><option value="draft">Quick drafts (720p)</option></select></label>
        <label className="flex items-center gap-1.5" title="Clips follow this project's campaign rules (upload the brief on the project's Campaign tab). With rules, Reze makes drafts and waits for your check before export.">Campaign
          <select className={inputCls} value={projectId} onChange={(e) => setProjectId(e.target.value)}>
            <option value="">None</option>
            {projects.data?.filter((p) => p.name !== "Autopilot").map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
        <label className="flex items-center gap-1.5" title="Fill: crop to full vertical. Keep frame: the whole original frame centred, with the hook above it, on a blurred, black or white background.">Frame
          <select className={inputCls} value={frame} onChange={(e) => setFrame(e.target.value as typeof frame)}>
            {FRAMES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
      </div>
      <InlineError error={fromLink.error ?? fromFile.error} />
      <div className="my-4 flex items-center gap-3 text-[11px] uppercase tracking-[0.18em] text-faint"><span className="h-px flex-1 bg-line" />or<span className="h-px flex-1 bg-line" /></div>
      <VideoDropzone onFile={(f) => fromFile.mutate(f)} busy={fromFile.isPending} disabled={fromLink.isPending}
        detail="Uploads into Reze's library; your original file is never changed" />
      <p className="mt-3 text-[11px] text-faint">Runs on this laptop: free, no API keys. Only clip videos you have the rights or campaign permission to use. Reze never posts anything.</p>
    </section>

    <div className="mx-auto max-w-6xl space-y-5">
      {runs.data?.length ? runs.data.map((r) => <RunCard key={r.id} run={r} onChange={refresh} />)
        : <Panel><EmptyState icon={<Wand2 size={22} />} title="No clips yet">Your clips appear here as Reze finishes them.</EmptyState></Panel>}
    </div>
  </>;
}

function RunCard({ run, onChange }: { run: Run; onChange: () => void }) {
  const act = useMutation({ mutationFn: (a: "cancel" | "resume") => api.post(`/jobs/${run.id}/${a}`), onSuccess: onChange });
  const active = ACTIVE.includes(run.status);
  const ready = run.clips.filter((c) => c.status === "done").length;
  return <section className="glass rounded-2xl p-4 sm:p-5">
    <header className="mb-3 flex flex-wrap items-center gap-2">
      <h2 className="min-w-0 flex-1 truncate text-[15px] font-medium" title={run.url ?? run.title}>{run.title}</h2>
      {run.niche_label && <Badge tone="accent" title="Detected from the transcript and title; change it on the next run if it's wrong">{run.niche_label}</Badge>}
      <Badge tone={run.status === "done" ? "ok" : run.status === "failed" ? "bad" : run.status === "cancelled" ? "neutral" : "info"}>
        {run.status === "done" ? `${ready} clip${ready === 1 ? "" : "s"} ready` : run.status}</Badge>
      {active && <Button variant="ghost" icon={<Square size={13} />} busy={act.isPending} onClick={() => act.mutate("cancel")}>Cancel</Button>}
      {["failed", "cancelled"].includes(run.status) && <Button icon={<RotateCcw size={13} />} busy={act.isPending} onClick={() => act.mutate("resume")}>Retry</Button>}
    </header>
    {active && <div className="mb-3 space-y-1.5"><div className="text-[12px] text-muted">{run.stage}</div><Progress value={run.progress} /></div>}
    {run.error && <p className="mb-3 text-[12px] text-bad">{run.error}</p>}
    <InlineError error={act.error} />
    {run.clips.length ? <div className="grid grid-cols-[repeat(auto-fill,minmax(190px,1fr))] gap-4">
      {run.clips.map((c, i) => <ClipCard key={c.clip_id} c={c} rank={i + 1} run={run} onChange={onChange} />)}</div>
      : !active && run.status === "done" && <p className="text-[13px] text-muted">{run.message ?? "No clip-worthy moments were found in this video."}</p>}
  </section>;
}

function ClipCard({ c, rank, run, onChange }: { c: ClipRow; rank: number; run: Run; onChange: () => void }) {
  const done = c.status === "done" && c.file_url;
  const [confirming, setConfirming] = useState(false);
  // The owner's approval is the human compliance decision; Reze then renders the 1080p final.
  const approve = useMutation({ mutationFn: () => api.post(`/clips/${c.clip_id}/approve-and-render`,
    { note: run.campaign ? `Checked against ${run.campaign} campaign rules on the Create page` : "Approved on the Create page" }),
    onSuccess: () => { setConfirming(false); onChange(); } });
  return <article className="flex flex-col overflow-hidden rounded-xl border border-line bg-black/20">
    <div className="relative aspect-[9/16] bg-black/40">
      {done ? <video className="h-full w-full object-cover" src={c.file_url!} controls playsInline preload="metadata" />
        : <div className="flex h-full flex-col items-center justify-center gap-2 p-3 text-center text-[12px] text-muted">
            {c.status === "failed" ? <span className="text-bad">{c.error ?? "Render failed"}</span> : <><Progress value={null} />Rendering…</>}
          </div>}
      <span className="pointer-events-none absolute left-2 top-2 rounded-md bg-black/60 px-1.5 py-0.5 text-[11px] font-semibold text-white backdrop-blur"
        title="Reze score: hook, completeness, payoff and pacing for this niche (0-100). A ranking, not a view prediction.">#{rank} · {Math.round(c.score ?? 0)}</span>
    </div>
    <div className="flex flex-1 flex-col gap-1.5 p-3">
      <p className="line-clamp-2 text-[13px] font-medium" title={c.why ?? undefined}>{c.hook || c.topic || "Clip"}</p>
      <p className="text-[11px] text-faint">{c.duration_s}s · {c.kind === "final" ? "1080p" : "720p draft"}{c.warnings.length ? ` · check: ${c.warnings.join(", ").replaceAll("_", " ")}` : ""}</p>
      {c.needs_approval && <p className="text-[11px] text-warn">Watch it, then approve to get the 1080p final</p>}
      <InlineError error={approve.error} />
      <div className="mt-auto flex flex-wrap gap-1.5 pt-1">
        {done && c.exportable && <a href={c.file_url!} download className="inline-flex h-7 items-center gap-1 rounded-md bg-accent px-2 text-[12px] font-medium text-accent-fg hover:brightness-110"><Download size={12} />MP4</a>}
        {done && c.export_url && <a href={c.export_url} download className="inline-flex h-7 items-center gap-1 rounded-md border border-line bg-raised px-2 text-[12px] hover:bg-hover" title="MP4 + captions + hook text + report"><Package size={12} />Pack</a>}
        {c.needs_approval && <Button variant="primary" className="h-7 px-2 text-[12px]" icon={<CheckCircle2 size={12} />}
          busy={approve.isPending} onClick={() => setConfirming(true)}>Approve → 1080p</Button>}
        <Link to={`/clips/${c.clip_id}`} className="inline-flex h-7 items-center gap-1 rounded-md border border-line bg-raised px-2 text-[12px] hover:bg-hover"><Pencil size={12} />Edit</Link>
      </div>
    </div>
    <ConfirmDialog open={confirming} title="Approve this clip?" confirmLabel="Approve & render 1080p" busy={approve.isPending}
      onCancel={() => setConfirming(false)} onConfirm={() => approve.mutate()}
      body={<>{run.campaign_checks.length ? <><p className="mb-2">You confirm this clip meets the {run.campaign} campaign checks:</p>
        <ul className="list-disc space-y-1 pl-5">{run.campaign_checks.filter((x) => !QUOTED.test(x)).map((x) => <li key={x}>{x}</li>)}</ul></>
        : <p>Reze will render the 1080p final of this clip.</p>}
        {run.logo_conflict && <p className="mt-2 text-bad">! A logo is attached, but the brief says: “{run.logo_conflict}”. Remove it in the campaign settings first.</p>}
        <p className="mt-2 text-[12px] text-faint">Hook: “{c.hook ?? "none"}” · edit first if anything is off.</p></>} />
  </article>;
}
