import { useCallback, useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Check, ChevronRight, Crosshair, History, Minus, Play, Plus, Scissors, X } from "lucide-react";
import { api, ApiError, fileName, fmt, type AuditEvent, type Candidate, type Project, type Source } from "../api";
import { Badge, Button, ConfirmDialog, EmptyState, ErrorState, IconButton, InlineError, Kbd, Panel, Spinner, inputCls, type Tone } from "../ui";
import { FRAMES, QUOTED } from "./CreatePage";

const STATUS_TONE: Record<string, Tone> = { accepted: "ok", rejected: "bad", modified: "warn", proposed: "neutral" };
const STATUS_LABEL: Record<string, string> = { accepted: "approved", rejected: "rejected", modified: "edited", proposed: "new" };

export function ReviewPage() {
  const { pid, sid } = useParams();
  const qc = useQueryClient();
  const video = useRef<HTMLVideoElement>(null);
  const source = useQuery({ queryKey: ["source", sid], queryFn: () => api.get<Source>(`/sources/${sid}`) });
  const project = useQuery({ queryKey: ["project", pid], queryFn: () => api.get<Project>(`/projects/${pid}`) });
  const cands = useQuery({ queryKey: ["candidates", sid],
                           queryFn: () => api.get<Candidate[]>(`/projects/${pid}/candidates?source_id=${sid}`) });
  const [selId, setSelId] = useState<string | null>(null);
  const [stopAt, setStopAt] = useState<number | null>(null);
  const list = cands.data ?? [];
  const sel = list.find((c) => c.id === selId) ?? list[0];

  // Stop playback at the end of the candidate being previewed.
  useEffect(() => {
    const v = video.current;
    if (!v || stopAt == null) return;
    const onTime = () => { if (v.currentTime >= stopAt) { v.pause(); setStopAt(null); } };
    v.addEventListener("timeupdate", onTime);
    return () => v.removeEventListener("timeupdate", onTime);
  }, [stopAt]);
  // Release the video decoder when leaving the page.
  useEffect(() => () => { const v = video.current; if (v) { v.pause(); v.removeAttribute("src"); v.load(); } }, []);

  const play = useCallback((from: number, to: number) => {
    const v = video.current;
    if (!v) return;
    v.currentTime = from;
    setStopAt(to);
    void v.play();
  }, []);

  const setStatus = useMutation({
    mutationFn: ({ id, status }: { id: string; status: string }) => api.patch(`/candidates/${id}`, { status }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["candidates", sid] }),
  });

  // Keyboard: J/K next/previous, Space play, A approve, R reject.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      // VIDEO: a focused player already toggles on Space itself; handling it too would cancel it out.
      if (["INPUT", "TEXTAREA", "SELECT", "VIDEO"].includes(t.tagName) || e.ctrlKey || e.metaKey || e.altKey || !sel) return;
      const i = list.findIndex((c) => c.id === sel.id);
      const go = (n: number) => { const c = list[Math.max(0, Math.min(list.length - 1, n))]; if (c) { setSelId(c.id); play(c.effective_start_s, c.effective_end_s); } };
      if (e.key === "j") go(i + 1);
      else if (e.key === "k") go(i - 1);
      else if (e.key === " ") { e.preventDefault(); const v = video.current; if (v) v.paused ? play(sel.effective_start_s, sel.effective_end_s) : v.pause(); }
      else if (e.key === "a") setStatus.mutate({ id: sel.id, status: "accepted" });
      else if (e.key === "r") setStatus.mutate({ id: sel.id, status: "rejected" });
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [list, sel, play, setStatus]);

  const crumbs = (
    <div className="mb-3 flex items-center gap-1 text-[12px] text-muted">
      <Link to="/projects" className="hover:text-fg">Projects</Link><ChevronRight size={12} />
      <Link to={`/projects/${pid}`} className="hover:text-fg">{project.data?.name ?? "…"}</Link><ChevronRight size={12} />
      <span className="truncate">{fileName(source.data?.original_path)}</span>
    </div>
  );

  if (cands.error) {
    const e = cands.error as ApiError;
    return (
      <>{crumbs}{e.code === "blind_protocol" ? (
        <Panel><EmptyState title="Candidates are hidden during your blind evaluation"
          action={<Link to={`/evaluations/${(e.detail as any)?.evaluation_id}`}><Button variant="primary">Go to your picks</Button></Link>}>
          {e.message}</EmptyState></Panel>
      ) : <ErrorState error={e} retry={() => cands.refetch()} />}</>
    );
  }

  return (
    <>
      {crumbs}
      <div className="mb-4 flex items-center justify-between">
        <h1 className="truncate text-xl font-semibold tracking-tight">Clip discovery</h1>
        <div className="flex items-center gap-3 text-[12px] text-faint">
          <span><Kbd>J</Kbd>/<Kbd>K</Kbd> next/prev</span><span><Kbd>Space</Kbd> play</span>
          <span><Kbd>A</Kbd> approve</span><span><Kbd>R</Kbd> reject</span>
        </div>
      </div>
      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_400px]">
        <div className="space-y-4">
          <div className="overflow-hidden rounded-md border border-line bg-black">
            <video ref={video} controls preload="metadata" className="mx-auto max-h-[56vh] w-full" src={`/api/v1/sources/${sid}/proxy`} />
          </div>
          {cands.isLoading ? <Spinner /> : sel ? <Detail key={sel.id} c={sel} pid={pid!} sid={sid!} video={video} play={play} /> : null}
          <BridgePanel sid={sid!} />
        </div>
        <div>
          <div className="mb-2 flex items-center justify-between text-[12px] text-muted">
            <span>{list.length} candidates · best first</span>
            <span>{list.filter((c) => c.status === "accepted").length} approved</span>
          </div>
          {list.length === 0 && !cands.isLoading && <Panel><EmptyState title="No candidates for this video" /></Panel>}
          <ol className="space-y-1.5">
            {list.map((c) => {
              const hook = c.hooks.find((h) => h.id === c.chosen_hook_id)?.text ?? c.evidence.find((e) => e.role === "hook")?.quote;
              return (
                <li key={c.id}>
                  <button onClick={() => { setSelId(c.id); play(c.effective_start_s, c.effective_end_s); }}
                          className={`w-full rounded-md border px-3 py-2.5 text-left transition-colors ${sel?.id === c.id
                            ? "border-accent/60 bg-raised" : "border-line bg-panel hover:border-line-strong hover:bg-hover"}`}>
                    <div className="flex items-center gap-2 text-[12px] text-muted">
                      <span className="tabular text-fg">#{c.rank}</span>
                      <Badge>{c.target}</Badge>
                      <span className="tabular">{fmt(c.effective_start_s)} – {fmt(c.effective_end_s)} · {(c.effective_end_s - c.effective_start_s).toFixed(1)} s</span>
                      <span className="ml-auto"><Badge tone={STATUS_TONE[c.status]}>{STATUS_LABEL[c.status]}</Badge></span>
                    </div>
                    <div className="mt-1.5 line-clamp-2 text-[13px]">“{hook}”</div>
                    <div className="tabular mt-1 flex gap-3 text-[12px] text-faint">
                      <span>score {c.score_total.toFixed(0)}{c.scored_by === "ai" ? " · AI" : ""}</span>
                      <span title="How reliable the transcript evidence is (speech amount and recognition confidence)">evidence {c.confidence.toFixed(2)}</span>
                    </div>
                  </button>
                </li>
              );
            })}
          </ol>
        </div>
      </div>
    </>
  );
}

type Frame = (typeof FRAMES)[number][0];

function Detail({ c, pid, sid, video, play }: { c: Candidate; pid: string; sid: string; video: React.RefObject<HTMLVideoElement | null>;
                                           play: (a: number, b: number) => void }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [confirming, setConfirming] = useState(false);
  const [frame, setFrame] = useState<Frame>(() => (localStorage.getItem(`reze.frame.${pid}`) as Frame) || "fill");
  const rules = useQuery({ queryKey: ["campaign-rules", pid], enabled: confirming,
    queryFn: () => api.get<{ manual_checks?: string[]; required_phrases?: string[] }>(`/projects/${pid}/campaign-rules`) });
  const logo = useQuery({ queryKey: ["campaign-logo", pid], enabled: confirming,
    queryFn: () => api.get<{ conflict: string | null }>(`/projects/${pid}/logo`) });
  const approve = useMutation({
    mutationFn: () => { localStorage.setItem(`reze.frame.${pid}`, frame);
      return api.post<{ clip_id: string }>(`/candidates/${c.id}/approve-and-render`, { note: "Approved in Review; campaign checks confirmed",
        framing: frame === "fill" ? "fill" : "fit", background: frame === "fill" ? "blur" : frame }); },
    onSuccess: (r) => navigate(`/clips/${r.clip_id}`) });
  const checks = [...(rules.data?.manual_checks ?? []).filter((x) => !QUOTED.test(x)),
    ...(rules.data?.required_phrases ?? []).map((x) => `Says or shows “${x}”`)];
  const [start, setStart] = useState(c.effective_start_s);
  const [end, setEnd] = useState(c.effective_end_s);
  const [hookText, setHookText] = useState("");
  const [showAudit, setShowAudit] = useState(false);
  const refresh = () => { qc.invalidateQueries({ queryKey: ["candidates", sid] }); qc.invalidateQueries({ queryKey: ["audit", c.id] }); };
  const patch = useMutation({ mutationFn: (b: object) => api.patch(`/candidates/${c.id}`, b), onSuccess: refresh });
  const addHook = useMutation({ mutationFn: () => api.post(`/candidates/${c.id}/hooks`, { text: hookText }),
                                onSuccess: () => { setHookText(""); refresh(); } });
  const makeClip = useMutation({ mutationFn: () => api.post<{ id: string }>(`/candidates/${c.id}/clip`),
                                 onSuccess: (clip) => navigate(`/clips/${clip.id}`) });
  const now = () => video.current?.currentTime ?? 0;
  const dirty = Math.abs(start - c.effective_start_s) > 0.001 || Math.abs(end - c.effective_end_s) > 0.001;
  const edited = c.adjusted_start_s != null || c.adjusted_end_s != null;

  return (
    <Panel title={<span className="flex items-center gap-2">Candidate #{c.rank} <Badge tone={STATUS_TONE[c.status]}>{STATUS_LABEL[c.status]}</Badge>
                    <Badge title="Campaign checks are available in the clip editor">campaign review in editor</Badge></span>}
           actions={<>
             <Button icon={<Scissors size={14} />} busy={makeClip.isPending} onClick={() => makeClip.mutate()}>Open editor</Button>
             <Button variant={c.status === "rejected" ? "danger" : "ghost"} icon={<X size={14} />} onClick={() => patch.mutate({ status: "rejected" })}>Reject</Button>
             <Button variant={c.status === "accepted" ? "primary" : "default"} icon={<Check size={14} />} onClick={() => setConfirming(true)}>Approve → 1080p</Button>
           </>}>
      <ConfirmDialog open={confirming} title="Approve and render?" confirmLabel="Approve & render 1080p" busy={approve.isPending}
        onCancel={() => setConfirming(false)} onConfirm={() => approve.mutate()}
        body={<>
          <p className="mb-3">Reze writes the hook (following this campaign's rules), renders the ready-to-export 1080p clip and opens it.</p>
          <label className="mb-3 flex items-center gap-2 text-[13px]">Frame
            <select className={inputCls} value={frame} onChange={(e) => setFrame(e.target.value as Frame)}>
              {FRAMES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
          {!!checks.length && <><p className="mb-1">You confirm this clip meets the campaign checks:</p>
            <ul className="list-disc space-y-1 pl-5 text-[13px]">{checks.map((x) => <li key={x}>{x}</li>)}</ul></>}
          {logo.data?.conflict && <p className="mt-2 text-bad">! A logo is attached, but the brief says: “{logo.data.conflict}”.</p>}
          <InlineError error={approve.error} />
        </>} />
      <div className="space-y-5">
        <InlineError error={makeClip.error} />
        <div className="flex flex-wrap items-end gap-4">
          <TimeField label="Start" value={start} onChange={setStart} onNow={() => setStart(now())} />
          <TimeField label="End" value={end} onChange={setEnd} onNow={() => setEnd(now())} />
          <div className="tabular pb-1.5 text-[13px] text-muted">{(end - start).toFixed(1)} s</div>
          <Button icon={<Play size={14} />} onClick={() => play(start, end)}>Preview</Button>
          <Button variant="primary" disabled={!dirty} busy={patch.isPending}
                  onClick={() => patch.mutate({ adjusted_start_s: start, adjusted_end_s: end })}>Save times</Button>
          {dirty && <Button variant="ghost" onClick={() => { setStart(c.effective_start_s); setEnd(c.effective_end_s); }}>Undo</Button>}
        </div>
        <InlineError error={patch.error} />
        <p className="tabular text-[12px] text-faint">
          Original recommendation: {fmt(c.start_s)} – {fmt(c.end_s)} ({(c.end_s - c.start_s).toFixed(1)} s)
          {edited && <> · <button className="underline hover:text-fg" onClick={() => { setStart(c.start_s); setEnd(c.end_s); }}>restore it</button></>}
        </p>

        <section>
          <h3 className="mb-1 text-[12px] text-muted">Why the agent picked this</h3>
          <p className="text-[13px]">{c.selection_rationale}</p>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {c.strengths.map((s) => <Badge key={s} tone="ok">+ {s}</Badge>)}
            {c.weaknesses.map((s) => <Badge key={s} tone="bad">− {s}</Badge>)}
          </div>
          <p className="mt-1.5 text-[12px] text-faint">{c.topic ? `Topic: ${c.topic} · ` : ""}{c.structure} · score {c.score_total.toFixed(0)}/100 · evidence confidence {c.confidence.toFixed(2)}</p>
        </section>

        <section>
          <h3 className="mb-1 text-[12px] text-muted">Transcript evidence</h3>
          <ul className="space-y-1 text-[13px]">
            {c.evidence.map((e) => <li key={e.id}><span className="mr-2 inline-block w-14 text-[12px] text-faint">{e.role}</span>“{e.quote}”</li>)}
          </ul>
        </section>

        <section>
          <h3 className="mb-1 text-[12px] text-muted">Hook (on-screen opener)</h3>
          <ul className="space-y-1">
            {c.hooks.map((h) => (
              <li key={h.id}>
                <label className="flex cursor-pointer items-center gap-2 rounded-sm px-1 py-0.5 text-[13px] hover:bg-hover">
                  <input type="radio" name={`hook-${c.id}`} checked={c.chosen_hook_id === h.id} onChange={() => patch.mutate({ chosen_hook_id: h.id })} />
                  <span className="flex-1">{h.text}</span><span className="text-[11px] text-faint">{h.source} · {h.hook_type}</span>
                </label>
              </li>
            ))}
          </ul>
          <form className="mt-2 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (hookText.trim()) addHook.mutate(); }}>
            <input className={`${inputCls} flex-1`} placeholder="Write your own hook" maxLength={200} value={hookText} onChange={(e) => setHookText(e.target.value)} />
            <Button type="submit" disabled={!hookText.trim()} busy={addHook.isPending}>Add</Button>
          </form>
        </section>

        <button className="flex items-center gap-1.5 text-[12px] text-muted hover:text-fg" onClick={() => setShowAudit(!showAudit)}>
          <History size={13} /> {showAudit ? "Hide" : "Show"} decision history
        </button>
        {showAudit && <AuditList cid={c.id} />}
      </div>
    </Panel>
  );
}

function TimeField({ label, value, onChange, onNow }: { label: string; value: number; onChange: (v: number) => void; onNow: () => void }) {
  // Keep the typed text while editing; reformatting on every keystroke made "12." jump back to "12.00".
  const [text, setText] = useState(value.toFixed(2));
  useEffect(() => setText(value.toFixed(2)), [value]);
  const commit = () => {
    const n = Number(text);
    if (text.trim() !== "" && Number.isFinite(n) && n >= 0) onChange(+n.toFixed(3));
    else setText(value.toFixed(2));
  };
  return (
    <label className="flex flex-col gap-1">
      <span className="text-[12px] text-muted">{label}</span>
      <div className="flex items-center gap-0.5">
        <IconButton label="−0.5 s" type="button" onClick={() => onChange(Math.max(0, +(value - 0.5).toFixed(3)))}><Minus size={14} /></IconButton>
        <input className={`${inputCls} tabular w-24 text-center`} type="number" step="0.1" min={0} value={text}
               onChange={(e) => setText(e.target.value)} onBlur={commit}
               onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); commit(); } }} />
        <IconButton label="+0.5 s" type="button" onClick={() => onChange(+(value + 0.5).toFixed(3))}><Plus size={14} /></IconButton>
        <IconButton label="Use the player's current time" type="button" onClick={onNow}><Crosshair size={14} /></IconButton>
      </div>
    </label>
  );
}

function AuditList({ cid }: { cid: string }) {
  const q = useQuery({ queryKey: ["audit", cid], queryFn: () => api.get<AuditEvent[]>(`/candidates/${cid}/audit`) });
  if (q.isLoading) return <Spinner />;
  const show = (o: Record<string, unknown> | null) =>
    o ? Object.entries(o).filter(([k]) => k !== "updated_at").map(([k, v]) => `${k}=${JSON.stringify(v)}`).join(", ") : "";
  return (
    <ul className="space-y-1 border-l border-line pl-3 text-[12px] text-muted">
      {q.data?.map((e) => (
        <li key={e.id}>
          <span className="tabular text-faint">{new Date(e.created_at).toLocaleTimeString()}</span> · <span className="text-fg">{e.actor}</span> · {e.entity_type.replace("_", " ")} {e.event_type}
          {e.event_type !== "created" && <> · {show(e.before)} → {show(e.after)}</>}
          {e.reason && <> · “{e.reason}”</>}
        </li>
      ))}
    </ul>
  );
}

function BridgePanel({ sid }: { sid: string }) {
  const qc = useQueryClient();
  const [call, setCall] = useState<{ call_id: string; prompt: string } | null>(null);
  const [reply, setReply] = useState("");
  const [copied, setCopied] = useState(false);
  const make = useMutation({ mutationFn: () => api.post<{ call_id: string; prompt: string }>("/ai/bridge/prompt", { source_id: sid, top_n: 10 }), onSuccess: setCall });
  const send = useMutation({ mutationFn: () => api.post("/ai/bridge/response", { call_id: call!.call_id, text: reply }),
                             onSuccess: () => { setCall(null); setReply(""); qc.invalidateQueries({ queryKey: ["candidates", sid] }); } });
  const err = send.error as ApiError | null;
  return (
    <details className="rounded-md border border-line bg-panel">
      <summary className="cursor-pointer px-4 py-2.5 text-[13px] text-muted hover:text-fg">Second opinion from your own ChatGPT or Claude chat (copy and paste, no API key)</summary>
      <div className="space-y-3 border-t border-line p-4">
        {!call && <Button onClick={() => make.mutate()} busy={make.isPending}>Make prompt for the top 10</Button>}
        <InlineError error={make.error} />
        {call && (<>
          <div className="flex items-center gap-2">
            <Button onClick={() => { void navigator.clipboard.writeText(call.prompt); setCopied(true); }}>{copied ? "Copied" : "Copy prompt"}</Button>
            <span className="text-[12px] text-faint">Paste it into your chat, then paste the JSON reply below.</span>
          </div>
          <textarea className="h-32 w-full rounded-md border border-line bg-bg p-2 font-mono text-[12px] outline-none focus:border-accent/70"
                    placeholder="Paste the reply here" value={reply} onChange={(e) => setReply(e.target.value)} />
          <Button variant="primary" disabled={!reply.trim()} busy={send.isPending} onClick={() => send.mutate()}>Apply reply</Button>
          {err && <p className="text-[13px] text-bad">{err.message}
            {(err.detail as any)?.attempts_left != null && ` · ${(err.detail as any).attempts_left} attempts left`}
            {(err.detail as any)?.status === "needs_human" && " · flagged for you: keep the heuristic ranking or make a new prompt"}</p>}
        </>)}
      </div>
    </details>
  );
}
