import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ChevronRight, Download, Film, Save, WandSparkles } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type Clip } from "../api";
import { Badge, Button, ErrorState, InlineError, PageHeader, Panel, Spinner, inputCls } from "../ui";

export function ClipEditorPage() {
  const { clipId } = useParams();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["clip", clipId], queryFn: () => api.get<Clip>(`/clips/${clipId}`),
    refetchInterval: (x) => x.state.data?.renders.some((r) => ["queued", "running", "waiting"].includes(r.status)) ? 1500 : false });
  const clip = q.data;
  const rev = clip?.current_revision;
  const edl = rev?.edit_decisions;
  const [start, setStart] = useState(0); const [end, setEnd] = useState(1);
  const [captionY, setCaptionY] = useState(0.62); const [cropX, setCropX] = useState(0.5);
  const [cropMode, setCropMode] = useState<"face" | "center" | "manual" | "fit">("face");
  const [bg, setBg] = useState<"blur" | "black" | "white">("blur");
  const [captionOn, setCaptionOn] = useState(true); const [hook, setHook] = useState("");
  const [captionStyle,setCaptionStyle]=useState<"word_pop"|"clean"|"background"|"outlined">("word_pop");
  const [complianceNote, setComplianceNote] = useState("I reviewed the campaign requirements and the rendered clip.");
  useEffect(() => { if (rev && edl) { setStart(edl.start_s); setEnd(edl.end_s); setCaptionY(edl.captions.y);
    setCropX(edl.crop.x_center ?? 0.5); setCropMode(edl.crop.mode); setBg(edl.crop.background ?? "blur"); setCaptionOn(edl.captions.enabled); setCaptionStyle(edl.captions.style); setHook(rev.hook_text ?? ""); } }, [rev?.id]);
  const refresh = () => qc.invalidateQueries({ queryKey: ["clip", clipId] });
  const save = useMutation({ mutationFn: () => api.post<Clip>(`/clips/${clipId}/revisions`, {
    changes: { start_s: start, end_s: end, crop: { mode: cropMode, background: bg, x_center: cropMode === "manual" ? cropX : null },
      captions: { enabled: captionOn, y: captionY, style: captionStyle } }, hook_text: hook, note: "Edited in Reze clip editor" }), onSuccess: refresh });
  const render = useMutation({ mutationFn: (kind: "draft" | "final") => api.post(`/clips/${clipId}/render`, { kind }), onSuccess: refresh });
  const check = useMutation({ mutationFn: () => api.post(`/clips/${clipId}/compliance/check`), onSuccess: refresh });
  const decision = useMutation({ mutationFn: (value: "approved" | "needs_changes") => api.post(`/clips/${clipId}/compliance/review`,
    { decision: value, note: complianceNote }), onSuccess: refresh });
  const approveAndRender = useMutation({ mutationFn: () => api.post(`/clips/${clipId}/approve-and-render`,
    { note: complianceNote }), onSuccess: refresh });
  if (q.isLoading) return <Spinner />;
  if (q.error || !clip || !rev || !edl) return <ErrorState error={q.error ?? new Error("Clip has no current revision")} retry={() => q.refetch()} />;
  const latest = clip.renders.find((r) => r.status === "done" && r.clip_revision_id === rev.id);
  const draftReady = clip.renders.some((r) => r.kind === "draft" && r.status === "done" && r.clip_revision_id === rev.id);
  const dirty = Math.abs(start - edl.start_s) > .001 || Math.abs(end - edl.end_s) > .001 || Math.abs(captionY - edl.captions.y) > .001
    || cropMode !== edl.crop.mode || (cropMode === "fit" && bg !== (edl.crop.background ?? "blur")) || (cropMode === "manual" && Math.abs(cropX - (edl.crop.x_center ?? .5)) > .001)
    || captionOn !== edl.captions.enabled || captionStyle !== edl.captions.style || hook !== (rev.hook_text ?? "");
  const field = (label: string, value: number, set: (v: number) => void, min: number, max: number, step = .01, disabled = false) => (
    <label className="flex flex-col gap-1 text-[12px] text-muted">{label}<input className={inputCls} type="number" value={value}
      min={min} max={max} step={step} disabled={disabled} onChange={(e) => set(Number(e.target.value))} /></label>);
  return <>
    <div className="mb-3 flex items-center gap-1 text-[12px] text-muted"><Link to="/projects">Projects</Link><ChevronRight size={12}/>
      <span>Clip editor</span><ChevronRight size={12}/><span className="tabular">Revision {rev.revision_no}</span></div>
    <PageHeader title="Clip editor" subtitle="Changes create an immutable revision. Your source video stays untouched."
      actions={<><Button icon={<Save size={14}/>} disabled={!dirty} busy={save.isPending} onClick={() => save.mutate()}>Save revision</Button>
        <Button icon={<WandSparkles size={14}/>} disabled={dirty} busy={render.isPending} onClick={() => render.mutate("draft")}>Render draft</Button></>} />
    <InlineError error={save.error ?? render.error}/>
    <div className="grid gap-5 xl:grid-cols-[380px_minmax(0,1fr)]">
      <div className="space-y-4">
        <Panel title="Edit decisions"><div className="grid grid-cols-2 gap-3">
          {field("Start (seconds)", start, setStart, 0, edl.end_s - 1, .1)}
          {field("End (seconds)", end, setEnd, start + 1, 180, .1)}
          <label className="flex flex-col gap-1 text-[12px] text-muted">Crop mode<select className={inputCls} value={cropMode}
            onChange={(e) => setCropMode(e.target.value as typeof cropMode)}><option value="face">Face-aware</option><option value="center">Center</option><option value="manual">Manual</option><option value="fit">Keep original frame</option></select></label>
          {cropMode === "fit" && <label className="flex flex-col gap-1 text-[12px] text-muted">Background<select className={inputCls} value={bg}
            onChange={(e) => setBg(e.target.value as typeof bg)}><option value="black">Black</option><option value="white">White</option><option value="blur">Blurred video</option></select></label>}
          {field("Manual crop center (0–1)", cropX, setCropX, 0, 1, .01, cropMode !== "manual")}
          {field("Caption height (0–1)", captionY, setCaptionY, .1, .9)}
          <label className="col-span-2 flex flex-col gap-1 text-[12px] text-muted">Caption style<select className={inputCls} value={captionStyle} onChange={(e)=>setCaptionStyle(e.target.value as typeof captionStyle)}>
            <option value="word_pop">Word-pop highlight</option><option value="background">Text with background</option><option value="clean">No background</option><option value="outlined">White text with black outline</option>
          </select></label>
          <label className="col-span-2 flex items-center gap-2 text-[13px]"><input type="checkbox" checked={captionOn} onChange={(e) => setCaptionOn(e.target.checked)}/>Burn captions into the video</label>
          <label className="col-span-2 flex flex-col gap-1 text-[12px] text-muted">Opening hook<input className={inputCls} value={hook} maxLength={120} onChange={(e) => setHook(e.target.value)}/></label>
        </div><p className="mt-3 text-[12px] text-faint">Face-aware crop uses the local model when available. Manual crop uses your selected center. Burned-text avoidance remains on by default.</p></Panel>
        <Panel title="Render checks">{clip.renders.length ? <div className="space-y-2">{clip.renders.map((r) => <div key={r.id} className="rounded border border-line p-2 text-[12px]">
          <div className="flex items-center justify-between"><span>{r.kind} · {new Date(r.created_at).toLocaleString()}</span><Badge tone={r.status === "done" ? "ok" : r.status === "failed" ? "bad" : "info"}>{r.status}</Badge></div>
          {r.job?.step && <div className="mt-1 text-muted">{r.job.step}{r.job.waiting_reason ? ` · ${r.job.waiting_reason}` : ""}</div>}
          {r.error && <p className="mt-1 text-bad">{r.error}</p>}
          {r.checks && <ul className="mt-1 grid grid-cols-2 gap-x-2">{Object.entries(r.checks).map(([k, v]) => <li key={k} className={v.ok ? "text-ok" : v.severity === "warning" ? "text-warn" : "text-bad"}>{v.ok ? "✓" : "!"} {k}</li>)}</ul>}
          {r.status === "done" && !r.exportable && <p className="mt-1 text-[11px] text-faint">Approve this clip (and its campaign checks) to download.</p>}
          {r.status === "done" && r.exportable && <div className="mt-1 flex gap-3"><a className="inline-flex items-center gap-1 text-accent hover:underline" href={`/api/v1/renders/${r.id}/file`} download><Download size={12}/>MP4</a>
            <a className="inline-flex items-center gap-1 text-accent hover:underline" href={`/api/v1/renders/${r.id}/export`} download><Download size={12}/>Export pack</a></div>}
        </div>)}</div> : <p className="text-[13px] text-muted">No renders yet.</p>}</Panel>
        <Panel title="Campaign checks" actions={<Button busy={check.isPending} onClick={() => check.mutate()}>Run checks</Button>}>
          <p className="mb-2 text-[12px] text-muted">Literal phrase checks inspect the transcript segment and hook. Human checklist items still need you to review the actual video.</p>
          {clip.compliance ? <><div className="mb-2"><Badge tone={clip.compliance.status === "approved" ? "ok" : clip.compliance.status === "needs_changes" ? "bad" : "warn"}>{clip.compliance.status.replace("_", " ")}</Badge></div>
            <ul className="space-y-1 text-[12px]">{clip.compliance.findings.filter((f) => f.kind !== "rules_snapshot").map((f, i) => <li key={i} className={f.passed === true ? "text-ok" : f.passed === false ? "text-bad" : "text-warn"}>{f.passed === true ? "✓" : f.passed === false ? "!" : "○"} {f.text}</li>)}</ul>
            {clip.compliance.status === "pending" && <div className="mt-3 space-y-2"><textarea className="min-h-16 w-full rounded-md border border-line bg-panel p-2 text-[12px]" value={complianceNote} onChange={(e) => setComplianceNote(e.target.value)}/>
              <div className="flex gap-2"><Button variant="danger" busy={decision.isPending} onClick={() => decision.mutate("needs_changes")}>Needs changes</Button></div></div>}
            {clip.compliance.findings.some((f)=>f.passed !== true && f.kind !== "rules_snapshot") &&
              <p className="mt-2 rounded border border-warn/25 bg-warn/5 p-2 text-[11px] text-muted">Reze flagged items that may need your attention. Review the clip and these notes; one approval click will queue the final render.</p>}
          </> : <p className="text-[12px] text-muted">No check has been run for this revision. If the project has no campaign rules, this section is optional.</p>}
          <div className="mt-3 space-y-1">
            <Button variant="primary" icon={<Film size={14}/>} disabled={!draftReady || dirty}
              busy={approveAndRender.isPending} onClick={() => approveAndRender.mutate()}>
              {draftReady ? "Approve & render final" : "Render a draft before approval"}
            </Button>
            <p className="text-[11px] text-faint">One approval records the candidate and campaign decision, then queues the final render. Export remains your action.</p>
          </div>
          <InlineError error={check.error ?? decision.error ?? approveAndRender.error}/>
        </Panel>
      </div>
      <div className="space-y-4">{latest ? <Panel title="Current revision preview"><video controls className="max-h-[70vh] w-full bg-black" src={`/api/v1/renders/${latest.id}/file`} /></Panel> :
        <Panel title="Preview"><div className="flex min-h-72 flex-col items-center justify-center gap-2 text-center text-muted"><Film size={32}/><p>Save your edits, then render a draft to preview them.</p></div></Panel>}
        <Panel title="Revision history"><ol className="flex flex-wrap gap-2">{clip.revisions.map((r) => <li key={r.id}><Badge tone={r.id === rev.id ? "accent" : "neutral"}>r{r.revision_no} · {new Date(r.created_at).toLocaleString()}</Badge></li>)}</ol></Panel>
      </div>
    </div>
  </>;
}
