import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Archive, ArchiveRestore, ChevronRight, FilePlus2, FileText, FlaskConical, Pencil, Play, RotateCcw, Square, Upload, Zap } from "lucide-react";
import { ago, api, fileName, fmt, type ActivityEvent, type Evaluation, type Job, type JobWithSource, type Project,
         type ProjectSummary, type Source } from "../api";
import { Badge, Button, ConfirmDialog, EmptyState, ErrorState, IconButton, InlineError, PageHeader, Panel, Progress,
         Spinner, VideoDropzone, inputCls, type Tone } from "../ui";
import { describe } from "./DashboardPage";

const ACTIVE = ["queued", "running", "waiting"];
const CATEGORIES = ["talking_head", "podcast", "gaming", "documentary", "educational", "entertainment"];
const LANGS = [["auto", "Auto-detect"], ["en", "English"], ["tl", "Tagalog"], ["taglish-prompted", "Taglish (prompted)"]];

export function ProjectPage() {
  const { pid } = useParams();
  const [searchParams] = useSearchParams();
  const qc = useQueryClient();
  const [tab, setTab] = useState<"videos" | "history" | "campaign">(() => searchParams.get("tab") === "campaign" ? "campaign" : "videos");
  const project = useQuery({
    queryKey: ["project", pid],
    queryFn: () => api.get<Project & { status: string }>(`/projects/${pid}`),
    refetchInterval: (q) => (q.state.data?.sources?.some((s) => ACTIVE.includes(s.latest_job?.status ?? "")) ? 1500 : false),
  });
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState("");
  const [confirmArchive, setConfirmArchive] = useState(false);
  const patch = useMutation({
    mutationFn: (b: object) => api.patch<ProjectSummary>(`/projects/${pid}`, b),
    onSuccess: () => { setEditing(false); setConfirmArchive(false); qc.invalidateQueries({ queryKey: ["project", pid] });
                       qc.invalidateQueries({ queryKey: ["projects"] }); },
  });

  if (project.isLoading) return <Spinner />;
  if (project.error) return <ErrorState error={project.error} retry={() => project.refetch()} />;
  const p = project.data!;
  const archived = p.status === "archived";

  return (
    <>
      <div className="mb-2 flex items-center gap-1 text-[12px] text-muted">
        <Link to="/projects" className="hover:text-fg">Projects</Link><ChevronRight size={12} /><span className="truncate">{p.name}</span>
      </div>
      <PageHeader
        title={editing ? (
          <form className="flex items-center gap-2" onSubmit={(e) => { e.preventDefault(); if (name.trim()) patch.mutate({ name }); }}>
            <input autoFocus className={`${inputCls} w-96 text-base`} value={name} maxLength={200}
                   onChange={(e) => setName(e.target.value)} onKeyDown={(e) => e.key === "Escape" && setEditing(false)} />
            <Button variant="primary" type="submit" busy={patch.isPending}>Save</Button>
            <Button variant="ghost" type="button" onClick={() => setEditing(false)}>Cancel</Button>
          </form>
        ) : (
          <span className="flex items-center gap-2">{p.name}{archived && <Badge>archived</Badge>}
            <IconButton label="Rename project" onClick={() => { setName(p.name); setEditing(true); }}><Pencil size={14} /></IconButton>
          </span>
        )}
        subtitle={`${p.sources?.length ?? 0} videos`}
        actions={archived
          ? <Button icon={<ArchiveRestore size={15} />} onClick={() => patch.mutate({ status: "active" })}>Restore</Button>
          : <Button variant="ghost" icon={<Archive size={15} />} onClick={() => setConfirmArchive(true)}>Archive</Button>}
      />
      <InlineError error={patch.error} />
      <ConfirmDialog open={confirmArchive} title="Archive this project?" confirmLabel="Archive"
        body="It disappears from lists and the dashboard. Nothing is deleted: videos, transcripts, candidates and history stay, and you can restore it any time. Your original video files are never touched."
        onConfirm={() => patch.mutate({ status: "archived" })} onCancel={() => setConfirmArchive(false)} busy={patch.isPending} />

      <div className="mb-4 flex gap-1 border-b border-line">
        {(["videos", "history", "campaign"] as const).map((t) => (
          <button key={t} onClick={() => setTab(t)}
                  className={`-mb-px border-b-2 px-3 pb-2 text-[13px] capitalize ${tab === t ? "border-accent text-fg" : "border-transparent text-muted hover:text-fg"}`}>
            {t}
          </button>
        ))}
      </div>

      {tab === "videos" ? <Videos pid={pid!} sources={p.sources ?? []} name={p.name} /> :
        tab === "history" ? <HistoryTab pid={pid!} /> : <CampaignRules pid={pid!} />}
    </>
  );
}

type CampaignRules = { required_phrases: string[]; prohibited_phrases: string[]; manual_checks: string[];
  posting_requirements?: string[];
  brief_summary?: string[]; brief_filename?: string | null; brief_ref?: string | null };
type BriefAnalysis = { filename: string; brief_ref: string; summary: string[];
  rules: Pick<CampaignRules, "required_phrases" | "prohibited_phrases" | "manual_checks" | "posting_requirements"> };

function CampaignRules({ pid }: { pid: string }) {
  const qc = useQueryClient();
  const briefInput = useRef<HTMLInputElement>(null);
  const [values, setValues] = useState({ required_phrases: "", prohibited_phrases: "", manual_checks: "", posting_requirements: "" });
  const [briefSummary, setBriefSummary] = useState<string[]>([]);
  const [briefFilename, setBriefFilename] = useState<string | null>(null);
  const [briefRef, setBriefRef] = useState<string | null>(null);
  const q = useQuery({ queryKey: ["campaign-rules", pid], queryFn: () => api.get<CampaignRules>(`/projects/${pid}/campaign-rules`),
    select: (r) => ({ values: { required_phrases: (r.required_phrases ?? []).join("\n"), prohibited_phrases: (r.prohibited_phrases ?? []).join("\n"),
      manual_checks: (r.manual_checks ?? []).join("\n"), posting_requirements: (r.posting_requirements ?? []).join("\n") },
      summary: r.brief_summary ?? [], filename: r.brief_filename ?? null, ref: r.brief_ref ?? null }) });
  useEffect(() => { if (q.data) { setValues(q.data.values); setBriefSummary(q.data.summary); setBriefFilename(q.data.filename); setBriefRef(q.data.ref); } }, [q.data]);
  const analyze = useMutation({ mutationFn: (file: File) => api.upload<BriefAnalysis>(
    `/projects/${pid}/campaign-brief/analyze?filename=${encodeURIComponent(file.name)}`, file),
    onSuccess: (result) => {
      setValues({ required_phrases: result.rules.required_phrases.join("\n"),
        prohibited_phrases: result.rules.prohibited_phrases.join("\n"), manual_checks: result.rules.manual_checks.join("\n"),
        posting_requirements: (result.rules.posting_requirements ?? []).join("\n") });
      setBriefSummary(result.summary); setBriefFilename(result.filename); setBriefRef(result.brief_ref);
    } });
  const save = useMutation({ mutationFn: () => api.put(`/projects/${pid}/campaign-rules`, {
    ...Object.fromEntries(Object.entries(values).map(([key, text]) => [key, text.split("\n").map((x) => x.trim()).filter(Boolean)])),
    brief_summary: briefSummary, brief_filename: briefFilename, brief_ref: briefRef }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["campaign-rules", pid] }); } });
  // Paste a screenshot of the brief straight from the clipboard (Win+Shift+S, then Ctrl+V).
  useEffect(() => {
    const onPaste = (e: ClipboardEvent) => {
      const file = Array.from(e.clipboardData?.files ?? []).find((f) => f.type.startsWith("image/"));
      if (file && !analyze.isPending) { e.preventDefault(); analyze.mutate(new File([file], file.name || "pasted-brief.png", { type: file.type })); }
    };
    window.addEventListener("paste", onPaste);
    return () => window.removeEventListener("paste", onPaste);
  }, [analyze]);
  if (q.isLoading || !q.data) return <Spinner/>;
  const control = (key: keyof typeof values, label: string, help: string) => <label className="flex flex-col gap-1 text-[13px]">
    <span>{label}</span><textarea className="min-h-24 rounded-md border border-line bg-panel p-2 text-[13px] outline-none focus:border-accent/70"
      value={values[key]} onChange={(e) => setValues({ ...values, [key]: e.target.value })} placeholder={help}/>
    <span className="text-[11px] text-faint">One item per line, up to 30 items.</span></label>;
  return <div className="max-w-3xl space-y-4"><Panel title="Campaign requirements">
    <p className="mb-4 text-[12px] text-muted">Upload the campaign brief to extract suggested rules. Video checks and platform/posting instructions are saved separately so account, payout, and post-lifetime requirements are not mistaken for things Reze can verify in a video.</p>
    <div className="mb-4 rounded-md border border-line bg-raised p-3">
      <input ref={briefInput} className="hidden" type="file" accept=".png,.jpg,.jpeg,.webp,.bmp,.pdf,.docx,.txt,.md,image/*,application/pdf,text/plain,text/markdown"
        onChange={(e) => { const file = e.target.files?.[0]; if (file) analyze.mutate(file); e.target.value = ""; }} />
      <div className="flex flex-wrap items-center gap-3">
        <FileText size={17} className="text-accent" />
        <span className="min-w-0 flex-1 text-[12px] text-muted">{briefFilename ? `Current brief: ${briefFilename}` : "Screenshot, PDF, DOCX, TXT or Markdown · or paste a screenshot (Ctrl+V) · read on this laptop"}</span>
        <Button type="button" icon={<Upload size={14}/>} busy={analyze.isPending} onClick={() => briefInput.current?.click()}>
          {analyze.isPending ? "Reading brief…" : "Upload campaign brief"}
        </Button>
      </div>
      <InlineError error={analyze.error}/>
      {!!briefSummary.length && <div className="mt-3 border-t border-line pt-3">
        <p className="mb-1 text-[12px] font-medium">Brief summary</p>
        <ul className="list-disc space-y-1 pl-5 text-[12px] text-muted">{briefSummary.map((sentence, i) => <li key={i}>{sentence}</li>)}</ul>
        <p className="mt-2 text-[11px] text-faint">These are sentences extracted from the brief. Check the suggested rules below before saving them.</p>
      </div>}
    </div>
    <div className="space-y-4">{control("required_phrases", "Required spoken or on-screen phrases", "Exact words that must appear in the clip")}
      {control("prohibited_phrases", "Prohibited phrases", "e.g. guaranteed results")}
      {control("manual_checks", "Video review checklist", "e.g. Confirm the source is official campaign footage")}
      {control("posting_requirements", "Posting and campaign notes", "e.g. Required hashtags, eligible platforms, payout region, post lifetime")}</div>
    <div className="mt-4"><Button variant="primary" busy={save.isPending} onClick={() => save.mutate()}>Save requirements</Button></div>
    <InlineError error={save.error}/>
  </Panel><CampaignLogo pid={pid}/></div>;
}

type Logo = { ref: string; corner: "top-left" | "top-right"; width: number; opacity: number };
type LogoState = { logo: Logo | null; conflict: string | null };

function CampaignLogo({ pid }: { pid: string }) {
  const qc = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const q = useQuery({ queryKey: ["campaign-logo", pid], queryFn: () => api.get<LogoState>(`/projects/${pid}/logo`) });
  const done = (r: LogoState) => qc.setQueryData(["campaign-logo", pid], r);
  const upload = useMutation({ mutationFn: (f: File) => api.upload<LogoState>(`/projects/${pid}/logo`, f), onSuccess: done });
  const place = useMutation({ mutationFn: (b: Partial<Logo>) => api.patch<LogoState>(`/projects/${pid}/logo`, { ...q.data?.logo, ...b }), onSuccess: done });
  const remove = useMutation({ mutationFn: () => api.del<LogoState>(`/projects/${pid}/logo`), onSuccess: done });
  const logo = q.data?.logo;
  const select = (label: string, value: string | number, options: [string | number, string][], key: keyof Logo) =>
    <label className="flex items-center gap-2 text-[12px]">{label}
      <select className="rounded-md border border-line bg-panel px-2 py-1" value={value} disabled={place.isPending}
        onChange={(e) => place.mutate({ [key]: key === "corner" ? e.target.value : Number(e.target.value) })}>
        {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>;
  return <Panel title="Campaign logo">
    <p className="mb-3 text-[12px] text-muted">For campaigns that require a logo. Reze puts it in a top corner of every draft and 1080p clip of this campaign and moves the hook below it. Your original video is never changed. Existing drafts get it when you approve them or render again.</p>
    <input ref={input} className="hidden" type="file" accept=".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp"
      onChange={(e) => { const f = e.target.files?.[0]; if (f) upload.mutate(f); e.target.value = ""; }} />
    <div className="flex flex-wrap items-center gap-3">
      {logo && <img src={`/api/v1/projects/${pid}/logo/file?v=${encodeURIComponent(logo.ref)}`} alt="Campaign logo"
        className="h-14 max-w-32 rounded border border-line bg-[repeating-conic-gradient(#444_0_25%,#222_0_50%)] bg-[length:12px_12px] object-contain p-1" />}
      <Button type="button" icon={<Upload size={14}/>} busy={upload.isPending} onClick={() => input.current?.click()}>
        {logo ? "Replace logo" : "Upload logo"}</Button>
      {logo && <Button type="button" busy={remove.isPending} onClick={() => remove.mutate()}>Remove</Button>}
    </div>
    {logo && <div className="mt-3 flex flex-wrap gap-4">
      {select("Corner", logo.corner, [["top-left", "Top left"], ["top-right", "Top right"]], "corner")}
      {select("Size", logo.width, [[0.12, "Small"], [0.18, "Medium"], [0.25, "Large"], [0.35, "Extra large"]], "width")}
      {select("Opacity", logo.opacity, [[1, "100%"], [0.9, "90%"], [0.7, "70%"], [0.5, "50%"]], "opacity")}
    </div>}
    {q.data?.conflict && <p className="mt-3 text-[12px] text-bad">! This brief says “{q.data.conflict}”. Remove the logo for this campaign.</p>}
    <p className="mt-2 text-[11px] text-faint">PNG with a transparent background looks best. Up to 5 MB.</p>
    <InlineError error={upload.error ?? place.error ?? remove.error}/>
  </Panel>;
}

function Videos({ pid, sources, name }: { pid: string; sources: Source[]; name: string }) {
  const nav = useNavigate();
  const [picked, setPicked] = useState<string[]>([]);
  const [adding, setAdding] = useState(sources.length === 0);
  const evalCreate = useMutation({
    mutationFn: () => api.post<Evaluation>("/evaluations", { name: `${name} – my picks`, source_ids: picked }),
    onSuccess: (e) => nav(`/evaluations/${e.id}`),
  });
  return (
    <div className="space-y-4">
      {adding ? <AddFootage pid={pid} onDone={() => setAdding(false)} canCancel={sources.length > 0} />
        : <Button icon={<FilePlus2 size={15} />} onClick={() => setAdding(true)}>Import video</Button>}

      <Panel pad={false}>
        {sources.length === 0 ? (
          <EmptyState title="No videos in this project">Import a video file to transcribe it and find clip candidates.</EmptyState>
        ) : (
          <ul className="divide-y divide-line">
            {sources.map((s) => (
              <SourceRow key={s.id} s={s} pid={pid} checked={picked.includes(s.id)}
                         onCheck={(on) => setPicked(on ? [...picked, s.id] : picked.filter((x) => x !== s.id))} />
            ))}
          </ul>
        )}
      </Panel>

      {sources.length > 0 && (
        <div className="flex items-center justify-between gap-4 rounded-md border border-line px-4 py-3 text-[13px] text-muted">
          <span><FlaskConical size={14} className="mr-1.5 inline" />Blind evaluation: tick videos, mark your own best moments first, then see how the agent's picks compare.</span>
          <Button disabled={!picked.length} busy={evalCreate.isPending} onClick={() => evalCreate.mutate()}>
            Start evaluation ({picked.length})
          </Button>
        </div>
      )}
    </div>
  );
}

function AddFootage({ pid, onDone, canCancel }: { pid: string; onDone: () => void; canCancel: boolean }) {
  const qc = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [f, setF] = useState({ language_mode: "auto", confirmed_category: "", rights_note: "", is_test_sample: false });
  const add = useMutation({
    mutationFn: () => {
      if (!file) throw new Error("Choose a video file first.");
      const params = new URLSearchParams({ filename: file.name, analyze: "true", language_mode: f.language_mode,
        is_test_sample: String(f.is_test_sample) });
      if (f.confirmed_category) params.set("confirmed_category", f.confirmed_category);
      if (f.rights_note) params.set("rights_note", f.rights_note);
      return api.upload<Source>(`/projects/${pid}/sources/upload?${params}`, file);
    },
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["project", pid] }); onDone(); },
  });
  return (
    <Panel title="Import video" actions={canCancel && <Button variant="ghost" onClick={onDone}>Cancel</Button>}>
      <div className="space-y-3">
        <VideoDropzone onFile={setFile} busy={add.isPending}
          detail={file ? `Selected: ${file.name} · ${(file.size / 1024 / 1024).toFixed(1)} MB` : undefined} />
        <div className="flex flex-wrap items-center gap-2">
          <select className={inputCls} value={f.language_mode} title="Transcription language"
                  onChange={(e) => setF({ ...f, language_mode: e.target.value })}>
            {LANGS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
          <select className={inputCls} value={f.confirmed_category} title="Footage type"
                  onChange={(e) => setF({ ...f, confirmed_category: e.target.value })}>
            <option value="">Footage type (optional)</option>
            {CATEGORIES.map((c) => <option key={c} value={c}>{c.replace("_", " ")}</option>)}
          </select>
          <input className={`${inputCls} min-w-64 flex-1`} placeholder="Rights note: where it came from, may you keep it?"
                 maxLength={1000} value={f.rights_note} onChange={(e) => setF({ ...f, rights_note: e.target.value })} />
          <label className="flex items-center gap-1.5 text-[13px] text-muted" title="Benchmark or test footage you won't publish">
            <input type="checkbox" checked={f.is_test_sample} onChange={(e) => setF({ ...f, is_test_sample: e.target.checked })} /> Test sample
          </label>
          <Button variant="primary" disabled={!file} busy={add.isPending} onClick={() => add.mutate()}>Import and analyze</Button>
        </div>
        <InlineError error={add.error} />
      </div>
    </Panel>
  );
}

const STATUS_TONE: Record<string, Tone> = { done: "ok", failed: "bad", cancelled: "neutral", running: "accent",
                                            queued: "neutral", waiting: "info" };

function SourceRow({ s, pid, checked, onCheck }: { s: Source; pid: string; checked: boolean; onCheck: (on: boolean) => void }) {
  const qc = useQueryClient();
  const j = s.latest_job;
  const act = useMutation({
    mutationFn: (what: "cancel" | "resume" | "analyze" | "prioritize") =>
      what === "analyze" ? api.post(`/sources/${s.id}/analyze`) : api.post(`/jobs/${j!.id}/${what}`),
    onSettled: () => { qc.invalidateQueries({ queryKey: ["project", pid] }); qc.invalidateQueries({ queryKey: ["jobs"] }); },
  });
  const confirmCategory = useMutation({
    mutationFn: () => api.patch(`/sources/${s.id}/metadata`, { confirmed_category: s.category_suggestion?.category }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["project", pid] }),
  });
  const active = j && ACTIVE.includes(j.status);
  return (
    <li className="flex items-center gap-4 px-4 py-3">
      <input type="checkbox" checked={checked} onChange={(e) => onCheck(e.target.checked)} title="Include in a blind evaluation" />
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <span className="truncate font-medium" title={s.original_path}>{s.display_name || fileName(s.original_path)}</span>
          {s.is_test_sample && <Badge>test</Badge>}
          {s.confirmed_category && <Badge>{s.confirmed_category.replace("_", " ")}</Badge>}
          {!s.confirmed_category && s.category_suggestion && <><Badge tone="info">Suggested: {s.category_suggestion.label}</Badge>
            <Button onClick={() => confirmCategory.mutate()} busy={confirmCategory.isPending}>Confirm category</Button></>}
        </div>
        <div className="tabular mt-0.5 text-[12px] text-muted">
          {s.width ? `${s.width}×${s.height} · ${s.fps} fps · ${fmt(s.duration_s)}` : "not probed yet"} · language {s.language_mode}
        </div>
        {j && <JobLine j={j} />}
      </div>
      <div className="flex items-center gap-1.5">
        {active && <IconButton label="Do this video first" onClick={() => act.mutate("prioritize")}><Zap size={15} /></IconButton>}
        {active && <IconButton label="Cancel processing" onClick={() => act.mutate("cancel")}><Square size={14} /></IconButton>}
        {j && ["failed", "cancelled"].includes(j.status) &&
          <Button icon={<RotateCcw size={14} />} onClick={() => act.mutate("resume")}>Resume</Button>}
        {(!j || j.status === "done") &&
          <IconButton label="Re-run analysis (cached steps are skipped)" onClick={() => act.mutate("analyze")}><RotateCcw size={14} /></IconButton>}
        <Link to={`/projects/${pid}/sources/${s.id}`}
              className={`inline-flex h-8 items-center gap-1.5 rounded-md px-3 text-[13px] ${s.candidate_count
                ? "bg-accent font-medium text-accent-fg hover:brightness-110" : "pointer-events-none bg-raised text-faint"}`}>
          <Play size={14} /> Review{s.candidate_count ? ` (${s.candidate_count})` : ""}
        </Link>
      </div>
    </li>
  );
}

function JobLine({ j }: { j: Job }) {
  return (
    <div className="mt-1.5 space-y-1">
      <div className="flex flex-wrap items-center gap-2 text-[12px]">
        <Badge tone={STATUS_TONE[j.status]}>{j.status === "waiting" ? "waiting for RAM" : j.status}</Badge>
        {j.status === "running" && <span className="text-muted">{j.step ?? "next step"}</span>}
        {j.waiting_reason && <span className="text-info">{j.waiting_reason}</span>}
        {j.error && <span className="text-bad">{j.error}</span>}
        {j.status === "done" && <span className="tabular text-faint">
          {Object.entries(j.step_seconds ?? {}).map(([k, v]) => `${k} ${v}s`).join(" · ")}</span>}
      </div>
      {j.status === "running" && <div className="max-w-sm"><Progress value={j.progress} /></div>}
    </div>
  );
}

function HistoryTab({ pid }: { pid: string }) {
  const [full, setFull] = useState(false);
  const q = useQuery({ queryKey: ["history", pid, full],
                       queryFn: () => api.get<{ events: ActivityEvent[]; jobs: JobWithSource[] }>(`/projects/${pid}/history?full=${full}`) });
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorState error={q.error} />;
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <Panel title="Decisions and changes" pad={false} actions={
        <label className="flex items-center gap-1.5 text-[12px] text-muted" title="Every row the agent created, e.g. each candidate and hook">
          <input type="checkbox" checked={full} onChange={(e) => setFull(e.target.checked)} /> Show machine steps
        </label>}>
        {q.data!.events.length === 0 ? <EmptyState title="No history yet" /> : (
          <ul className="divide-y divide-line">
            {q.data!.events.map((e) => (
              <li key={e.id} className="px-4 py-2 text-[13px]">
                {describe(e)} <span className="text-muted">· {e.source_name}</span>
                <div className="text-[12px] text-faint">{new Date(e.created_at).toLocaleString()}{e.reason ? ` · "${e.reason}"` : ""}</div>
              </li>
            ))}
          </ul>
        )}
      </Panel>
      <Panel title="Processing runs" pad={false}>
        {q.data!.jobs.length === 0 ? <EmptyState title="No jobs yet" /> : (
          <ul className="divide-y divide-line">
            {q.data!.jobs.map((j) => (
              <li key={j.id} className="px-4 py-2 text-[13px]">
                <div className="flex justify-between gap-3">
                  <span className="truncate">{j.type} · {fileName(j.source_name)}</span>
                  <Badge tone={STATUS_TONE[j.status]}>{j.status}</Badge>
                </div>
                <div className="text-[12px] text-faint">{ago(j.created_at)}{j.error ? ` · ${j.error}` : ""}</div>
              </li>
            ))}
          </ul>
        )}
      </Panel>
    </div>
  );
}
