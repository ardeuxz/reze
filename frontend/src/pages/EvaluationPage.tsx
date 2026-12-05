import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "react-router-dom";
import { Lock } from "lucide-react";
import { api, fileName, fmt, type Evaluation, type Source } from "../api";
import { Button, ConfirmDialog, ErrorState, InlineError, PageHeader, Panel, Spinner, inputCls } from "../ui";

// Blind protocol (plan R5): you mark your own best moments before any agent candidate is visible.
export function EvaluationPage() {
  const { eid } = useParams();
  const qc = useQueryClient();
  const ev = useQuery({ queryKey: ["evaluation", eid], queryFn: () => api.get<Evaluation>(`/evaluations/${eid}`) });
  const [sid, setSid] = useState<string | null>(null);
  const [confirm, setConfirm] = useState(false);
  const lock = useMutation({ mutationFn: () => api.post(`/evaluations/${eid}/lock`),
                             onSuccess: () => { setConfirm(false); qc.invalidateQueries({ queryKey: ["evaluation", eid] }); } });
  const locked = !!ev.data?.picks_locked_at;
  const report = useQuery({ queryKey: ["report", eid], enabled: locked, queryFn: () => api.get<any>(`/evaluations/${eid}/report`) });
  if (ev.isLoading) return <Spinner />;
  if (ev.error) return <ErrorState error={ev.error} />;
  const e = ev.data!;
  const current = sid ?? e.source_ids[0];

  return (
    <>
      <PageHeader title={e.name} subtitle={locked ? "Your picks are locked. The agent's candidates are visible again."
        : "Watch each video and mark the moments you would clip. The agent's candidates stay hidden until you lock."}
        actions={!locked && <Button variant="primary" icon={<Lock size={14} />} disabled={!e.moments?.length} onClick={() => setConfirm(true)}>Lock my picks</Button>} />
      <ConfirmDialog open={confirm} title="Lock your picks?" confirmLabel="Lock and show results" busy={lock.isPending}
        body="After locking, the agent's candidates become visible. Picks you add later are not counted in the hit rate."
        onConfirm={() => lock.mutate()} onCancel={() => setConfirm(false)} />
      <InlineError error={lock.error} />

      <div className="mb-3 flex flex-wrap gap-1.5">
        {e.source_ids.map((s) => <SourceTab key={s} sid={s} active={s === current} onClick={() => setSid(s)} />)}
      </div>
      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_360px]">
        <Marker key={current} eid={eid!} sid={current} />
        <div className="space-y-5">
          <Panel title={`Your picks (${e.moments?.length ?? 0})`} pad={false}>
            <ul className="divide-y divide-line text-[13px]">
              {e.moments?.map((m) => (
                <li key={m.id} className="px-4 py-2">
                  <span className="tabular">{fmt(m.start_s)} – {fmt(m.end_s)}</span>{m.label && <span className="text-muted"> · {m.label}</span>}
                  {!m.entered_before_ai_results && <div className="text-[12px] text-faint">added after locking: not counted</div>}
                </li>
              ))}
              {!e.moments?.length && <li className="px-4 py-3 text-muted">No picks yet.</li>}
            </ul>
          </Panel>
          {report.data && (
            <Panel title="How the agent did">
              <p className="text-[13px]">Top 5 found <b>{report.data.hit_rate_top5}</b> of your picks · top 10: <b>{report.data.hit_rate_top10}</b></p>
              <p className="mt-1 text-[12px] text-faint">A pick counts as found when a candidate covers at least {report.data.min_overlap * 100}% of it.</p>
              {report.data.note && <p className="mt-2 text-[12px] text-warn">{report.data.note}</p>}
            </Panel>
          )}
        </div>
      </div>
    </>
  );
}

function SourceTab({ sid, active, onClick }: { sid: string; active: boolean; onClick: () => void }) {
  const q = useQuery({ queryKey: ["source", sid], queryFn: () => api.get<Source>(`/sources/${sid}`) });
  return <Button variant={active ? "primary" : "default"} onClick={onClick}>{fileName(q.data?.original_path) || "…"}</Button>;
}

function Marker({ eid, sid }: { eid: string; sid: string }) {
  const qc = useQueryClient();
  const v = useRef<HTMLVideoElement>(null);
  const [inT, setIn] = useState<number | null>(null);
  const [outT, setOut] = useState<number | null>(null);
  const [label, setLabel] = useState("");
  useEffect(() => () => { const el = v.current; if (el) { el.pause(); el.removeAttribute("src"); el.load(); } }, []);
  const add = useMutation({
    mutationFn: () => api.post(`/evaluations/${eid}/moments`, { source_id: sid, start_s: inT, end_s: outT, label: label || null }),
    onSuccess: () => { setIn(null); setOut(null); setLabel(""); qc.invalidateQueries({ queryKey: ["evaluation", eid] }); },
  });
  return (
    <Panel pad={false}>
      <div className="bg-black"><video ref={v} controls preload="metadata" className="mx-auto max-h-[52vh] w-full" src={`/api/v1/sources/${sid}/proxy`} /></div>
      <div className="flex flex-wrap items-center gap-2 p-3">
        <Button onClick={() => setIn(v.current?.currentTime ?? 0)}>Mark in {inT != null && <span className="tabular text-muted">{fmt(inT)}</span>}</Button>
        <Button onClick={() => setOut(v.current?.currentTime ?? 0)}>Mark out {outT != null && <span className="tabular text-muted">{fmt(outT)}</span>}</Button>
        <input className={`${inputCls} flex-1`} placeholder="Why this moment (optional)" value={label} onChange={(e) => setLabel(e.target.value)} />
        <Button variant="primary" disabled={inT == null || outT == null} busy={add.isPending} onClick={() => add.mutate()}>Save pick</Button>
      </div>
      <div className="px-3 pb-3"><InlineError error={add.error} /></div>
    </Panel>
  );
}
