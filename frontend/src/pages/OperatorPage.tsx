import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, Play, Layers3, FileText } from "lucide-react";
import { api, type Job, type Project, type Source } from "../api";
import { Badge, Button, ErrorState, InlineError, PageHeader, Panel, Spinner, VideoDropzone, inputCls } from "../ui";

type Skill = { id: string; name: string; version: string; description: string; tools: string[]; permissions: Record<string, string>;
  approval_gates: string[]; resource_policy: string; prompt?: string };
type Plan = { skill_id: string; action: string; source_id: string; source_name: string; steps: string[];
  resource: string; external_api_cost: number; note: string };
type TaskRequest = { skill_id: string; action: "analyze_source" | "discover_candidates" | "prepare_drafts";
  source_id: string; top_n: number; confirmed: boolean };
type Batch = { id: string; project_id: string; status: string; items: { source_id: string; source_name: string;
  job_id: string; status: string; step: string | null; progress: number; error: string | null; waiting_reason: string | null }[] };

export function OperatorPage() {
  const qc = useQueryClient();
  const skills = useQuery({ queryKey: ["operator-skills"], queryFn: () => api.get<Skill[]>("/operator/skills") });
  const projects = useQuery({ queryKey: ["projects"], queryFn: () => api.get<Project[]>("/projects") });
  const details = useQueries({ queries: (projects.data ?? []).map((p) => ({ queryKey: ["project", p.id], queryFn: () => api.get<Project & { sources?: Source[] }>(`/projects/${p.id}`) })) });
  const sources = details.flatMap((q, i) => (q.data?.sources ?? []).map((source) => ({ source, projectName: projects.data?.[i]?.name ?? "Project" })));
  const [sourceId, setSourceId] = useState(""); const [action, setAction] = useState<"analyze_source" | "discover_candidates" | "prepare_drafts">("analyze_source");
  const [topN, setTopN] = useState(3);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [uploadProjectId, setUploadProjectId] = useState("");
  const [sourceUrl, setSourceUrl] = useState("");
  const [instruction, setInstruction] = useState("");
  const [conversation, setConversation] = useState<{speaker:"you"|"reze";text:string}[]>([]);
  const briefInput = useRef<HTMLInputElement>(null);
  const [briefSummary, setBriefSummary] = useState<string[]>([]);
  const brief = useMutation({ mutationFn: async ({file,projectId}:{file:File;projectId:string}) => {
    const result = await api.upload<{filename:string;brief_ref:string;summary:string[];rules:Record<string,unknown>}>(
      `/projects/${projectId}/campaign-brief/analyze?filename=${encodeURIComponent(file.name)}`,file);
    await api.put(`/projects/${projectId}/campaign-rules`,{...result.rules,brief_summary:result.summary,brief_filename:result.filename,brief_ref:result.brief_ref});
    return result;
  },onSuccess:(result)=>{setBriefSummary(result.summary);qc.invalidateQueries({queryKey:["projects"]});}});
  const [plan, setPlan] = useState<Plan | null>(null);
  const [batchProject, setBatchProject] = useState(""); const [batchPreview, setBatchPreview] = useState<Record<string, unknown> | null>(null);
  const [batchId, setBatchId] = useState<string | null>(null); const [batchConfirmed, setBatchConfirmed] = useState(false);
  const batchPlan = useMutation({ mutationFn: (projectId: string) => api.post<Record<string, unknown>>(`/operator/projects/${projectId}/batch/preview`),
    onSuccess: (data) => { setBatchPreview(data); setBatchConfirmed(false); } });
  const batchStart = useMutation({ mutationFn: (projectId: string) => api.post<Batch>(`/operator/projects/${projectId}/batch?confirmed=true`),
    onSuccess: (data) => { setBatchId(data.id); setBatchConfirmed(false); qc.invalidateQueries({ queryKey: ["jobs"] }); } });
  const batchStatus = useQuery({ queryKey: ["operator-batch", batchId], queryFn: () => api.get<Batch>(`/operator/batches/${batchId}`),
    enabled: !!batchId, refetchInterval: (q) => q.state.data?.status === "done" || q.state.data?.status === "failed" ? false : 1800 });
  const preview = useMutation({ mutationFn: (body: TaskRequest) => api.post<Plan>("/operator/tasks/preview", body),
    onSuccess: (p) => { setPlan(p); } });
  const start = useMutation({ mutationFn: (body: TaskRequest) => api.post<{ job_id: string; reused: boolean; plan: Plan }>("/operator/tasks", body),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["jobs"] }); } });
  const upload = useMutation({
    mutationFn: ({ file, projectId }: { file: File; projectId: string }) =>
      api.upload<Source>(`/projects/${projectId}/sources/upload?filename=${encodeURIComponent(file.name)}&analyze=false`, file),
    onSuccess: async (source) => {
      setSourceId(source.id); setAction("prepare_drafts"); setPlan(null); setUploadOpen(false);
      preview.reset(); start.reset();
      await qc.invalidateQueries({ queryKey: ["project"] });
    },
  });
  const download = useMutation({
    mutationFn: ({ url, projectId }: { url: string; projectId: string }) =>
      api.post<Source>(`/projects/${projectId}/sources/download`, { url }),
    onSuccess: async (source) => {
      setSourceId(source.id); setAction("prepare_drafts"); setUploadOpen(false); setPlan(null);
      preview.reset(); start.reset();
      await qc.invalidateQueries({ queryKey: ["project"] });
      const task: TaskRequest = { skill_id: "short_form_editor", action: "prepare_drafts", source_id: source.id,
        top_n: topN, confirmed: true };
      try {
        await preview.mutateAsync(task);
        await start.mutateAsync(task);
      } catch { /* The source stays imported; the task error is shown in the preview panel. */ }
    },
  });
  const job = useQuery({ queryKey: ["operator-job", start.data?.job_id],
    queryFn: () => api.get<Job>(`/jobs/${start.data!.job_id}`), enabled: !!start.data?.job_id,
    refetchInterval: (q) => q.state.data && ["done", "failed", "cancelled"].includes(q.state.data.status) ? false : 1200 });
  const sendInstruction = async () => {
    const text=instruction.trim();
    if (!text || !sourceId) return;
    setConversation((prev)=>[...prev,{speaker:"you",text}]); setInstruction("");
    try {
      const interpreted=await api.post<{action:TaskRequest["action"]|"edit_clip"|"clarify";reply:string;top_n:number;skill_id:string;changes:Record<string,unknown>}>(
        "/operator/chat/plan",{message:text,source_id:sourceId});
      if(interpreted.action === "clarify") { setConversation((prev)=>[...prev,{speaker:"reze",text:interpreted.reply}]); return; }
      if(interpreted.action === "edit_clip") {
        const edited=await api.post<{clip_id:string;clip_title:string;render:{status:string}}>('/operator/chat/apply-edit',
          {source_id:sourceId,changes:interpreted.changes});
        await qc.invalidateQueries({queryKey:["clip",edited.clip_id]});
        setConversation((prev)=>[...prev,{speaker:"reze",text:`${interpreted.reply} I’ve saved a new revision of ${edited.clip_title} and queued a draft preview for your review.`}]);
        return;
      }
      const nextAction=interpreted.action;
      const task:TaskRequest={skill_id:interpreted.skill_id as TaskRequest["skill_id"],action:nextAction,source_id:sourceId,top_n:interpreted.top_n,confirmed:true};
      setAction(nextAction); setTopN(interpreted.top_n);
      await preview.mutateAsync({...task,confirmed:false});
      const result=await start.mutateAsync(task);
      return result;
    } catch (error) {
      setConversation((prev)=>[...prev,{speaker:"reze",text:error instanceof Error ? error.message : "I couldn’t start that task."}]);
    }
  };
  if (skills.error || projects.error) return <ErrorState error={skills.error ?? projects.error}/>;
  if (skills.isLoading || projects.isLoading) return <Spinner/>;
  const skill = skills.data?.find((item) => item.id === "video_clipping");
  const editorSkill = skills.data?.find((item) => item.id === "short_form_editor");
  return <><PageHeader title="Reze operator" subtitle="Choose a supported skill. Reze previews the steps before starting a local task."/>
    <Panel title={<span className="flex items-center gap-2"><Layers3 size={15}/>Prepare a campaign batch</span>} className="mb-4">
      <p className="mb-3 text-[12px] text-muted">Preview up to five source videos, then queue each through the existing resumable draft workflow. Jobs run one at a time and wait for configured RAM limits.</p>
      <div className="flex flex-wrap items-end gap-3">
        <label className="flex min-w-64 flex-col gap-1 text-[12px] text-muted">Project<select className={inputCls} value={batchProject} onChange={(e)=>{setBatchProject(e.target.value);setBatchPreview(null);setBatchConfirmed(false);}}>
          <option value="">Choose a project</option>{projects.data?.map((p)=><option key={p.id} value={p.id}>{p.name}</option>)}
        </select></label>
        <Button disabled={!batchProject} busy={batchPlan.isPending} onClick={()=>batchPlan.mutate(batchProject)}>Preview batch</Button>
        {batchPreview && <><Badge>{String(batchPreview.ready_count ?? 0)} will queue · limit {String(batchPreview.limit ?? 5)}</Badge>
          <label className="flex items-center gap-2 text-[12px]"><input type="checkbox" checked={batchConfirmed} onChange={(e)=>setBatchConfirmed(e.target.checked)}/>Queue this batch</label>
          <Button variant="primary" disabled={!batchConfirmed} busy={batchStart.isPending} onClick={()=>batchStart.mutate(batchProject)}>Start batch</Button></>}
      </div>
      <InlineError error={batchPlan.error ?? batchStart.error ?? batchStatus.error}/>
      {batchPreview && <><p className="mt-2 text-[11px] text-faint">{String(batchPreview.note)} · {String(batchPreview.omitted_count ?? 0)} additional eligible source(s) beyond this batch cap · {String(batchPreview.locked_count ?? 0)} evaluation-locked · {String(batchPreview.active_analysis_count ?? 0)} already analyzing.</p>
        {!!(batchPreview.sources as {id:string;name:string;category_suggestion?:{label:string}|null}[] | undefined)?.length &&
          <ul className="mt-2 flex flex-wrap gap-2 text-[11px] text-muted">{(batchPreview.sources as {id:string;name:string;category_suggestion?:{label:string}|null}[]).map((x)=><li key={x.id} className="rounded border border-line bg-raised px-2 py-1">{x.name}{x.category_suggestion ? ` · suggestion: ${x.category_suggestion.label}` : ""}</li>)}</ul>}
      </>}
      {batchStatus.data && <div className="mt-3 space-y-2">{batchStatus.data.items.map((item)=><div key={item.source_id} className="flex flex-wrap items-center gap-2 rounded border border-line bg-raised p-2 text-[12px]">
        <span className="min-w-36 flex-1">{item.source_name}</span><Badge tone={item.status === "done" ? "ok" : item.status === "failed" ? "bad" : "info"}>{item.status}</Badge>
        {item.step && <span className="text-muted">{item.step}</span>}{item.waiting_reason && <span className="text-warn">{item.waiting_reason}</span>}{item.error && <span className="text-bad">{item.error}</span>}
        <Link to={`/projects/${batchStatus.data.project_id}`} className="text-accent hover:underline">Open campaign</Link>
      </div>)}</div>}
    </Panel>
    {skill && <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_360px]">
      <Panel title={<span className="flex items-center gap-2"><Bot size={15}/>{skill.name}<Badge tone="accent">v{skill.version}</Badge></span>}>
        <p className="mb-4 text-[13px] text-muted">{skill.description}</p>
        <div className="grid gap-3 md:grid-cols-2">
          <label className="flex flex-col gap-1 text-[12px] text-muted">Video source<select className={inputCls} value={sourceId} onChange={(e) => {
            if (e.target.value === "__upload__") { setUploadOpen(true); setPlan(null); start.reset(); download.reset(); }
            else { setSourceId(e.target.value); setUploadOpen(false); setPlan(null); start.reset(); download.reset(); }
          }}>
            <option value="">Choose a video</option>{sources.map(({ source, projectName }) => <option key={source.id} value={source.id}>{projectName} · {source.display_name || "video"} · {source.status}</option>)}
            <option value="__upload__">Upload from computer…</option></select></label>
        </div>
        {uploadOpen && <div className="mt-3 flex flex-wrap items-end gap-2 rounded-md border border-line bg-raised p-3">
          <label className="flex min-w-52 flex-1 flex-col gap-1 text-[12px] text-muted">Import into project
            <select className={inputCls} value={uploadProjectId || projects.data?.[0]?.id || ""} onChange={(e) => setUploadProjectId(e.target.value)}>
              <option value="">Choose a project</option>{(projects.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </label>
          <input ref={briefInput} className="hidden" type="file" accept=".png,.jpg,.jpeg,.webp,.bmp,.pdf,.docx,.txt,.md,image/*,application/pdf,text/plain,text/markdown"
            onChange={(e)=>{const file=e.target.files?.[0];const projectId=uploadProjectId||projects.data?.[0]?.id;if(file&&projectId)brief.mutate({file,projectId});e.currentTarget.value="";}}/>
          <Button icon={<FileText size={14}/>} busy={brief.isPending} disabled={!(uploadProjectId||projects.data?.[0]?.id)} onClick={()=>briefInput.current?.click()}>Import campaign brief</Button>
          <InlineError error={brief.error}/>
          {!!briefSummary.length && <p className="w-full text-[11px] text-ok">Brief parsed and saved: {briefSummary.join(" · ")}</p>}
          <div className="w-full">
            <VideoDropzone disabled={!(uploadProjectId || projects.data?.[0]?.id)} busy={upload.isPending}
              detail="Copies into Reze’s local library (up to 20 GiB). Analysis starts with the selected task."
              onFile={(file) => { const target = uploadProjectId || projects.data?.[0]?.id;
                if (target) upload.mutate({ file, projectId: target }); }} />
            {!(uploadProjectId || projects.data?.[0]?.id) && <p className="mt-1 text-[11px] text-warn">Create or select a project before importing a video.</p>}
          </div>
          <InlineError error={upload.error}/>
          <div className="w-full border-t border-line pt-3">
            <label className="mb-2 flex flex-col gap-1 text-[12px] text-muted">Campaign-provided video link
              <input className={`${inputCls} w-full`} type="url" placeholder="https://…" value={sourceUrl}
                onChange={(e) => setSourceUrl(e.target.value)} />
            </label>
            <div className="flex flex-wrap items-center gap-3">
              <Button variant="primary" disabled={!sourceUrl.trim() || !(uploadProjectId || projects.data?.[0]?.id)} busy={download.isPending}
                onClick={() => download.mutate({ url: sourceUrl.trim(), projectId: uploadProjectId || projects.data![0].id })}>
                {download.isPending ? "Downloading and preparing…" : "Download and prepare drafts"}
              </Button>
              {/^https:\/\//i.test(sourceUrl) && <a href={sourceUrl} target="_blank" rel="noreferrer" className="text-[12px] text-accent hover:underline">Open link in browser</a>}
            </div>
            <p className="mt-2 text-[11px] text-faint">Public direct video links and public Drive files download locally, then Reze starts its draft workflow. Sign-in protected Whop/Drive pages must be downloaded in your browser and dropped above; Reze will not bypass logins.</p>
            <InlineError error={download.error}/>
          </div>
        </div>}
        {action === "prepare_drafts" && <label className="mt-3 flex max-w-xs flex-col gap-1 text-[12px] text-muted">Draft clips to prepare
          <select className={inputCls} value={topN} onChange={(e) => { setTopN(Number(e.target.value)); setPlan(null); }}>
            <option value={1}>1 best candidate</option><option value={2}>2 best candidates</option><option value={3}>3 best candidates</option>
          </select></label>}
        <Panel title="Tell Reze what to do" className="mt-4">
          <p className="mb-2 text-[11px] text-muted">Use a plain instruction for the selected video. Reze can analyze, find candidates, prepare drafts, or revise supported clip settings; final approval stays with you. Chat runs locally through Ollama (model: qwen2.5:3b). If it is offline, start the local Ollama launcher; the first response can take longer while the model loads.</p>
          {conversation.length>0&&<div className="mb-3 max-h-36 space-y-2 overflow-auto">{conversation.slice(-6).map((m,i)=><p key={i} className="text-[12px]"><strong className="text-accent">{m.speaker === "you" ? "You" : "Reze"}:</strong> {m.text}</p>)}</div>}
          <form className="flex gap-2" onSubmit={(e)=>{e.preventDefault();void sendInstruction();}}>
            <input className={`${inputCls} min-w-0 flex-1`} value={instruction} onChange={(e)=>setInstruction(e.target.value)} placeholder="Clip the strongest moments and prepare drafts…" disabled={!sourceId}/>
            <Button variant="primary" type="submit" icon={<Play size={14}/>} busy={preview.isPending||start.isPending} disabled={!sourceId||!instruction.trim()}>Send</Button>
          </form>
        </Panel>
        <InlineError error={preview.error ?? start.error}/>
        {plan && <div className="mt-4 space-y-3 rounded-md border border-line bg-raised p-3 text-[13px]">
          <div className="font-medium">Plan for {plan.source_name}</div><ol className="list-decimal pl-5 text-muted">{plan.steps.map((step) => <li key={step}>{step}</li>)}</ol>
          <div className="flex flex-wrap gap-2"><Badge>{plan.resource}</Badge><Badge tone="ok">External API cost: $0</Badge></div><p className="text-[12px] text-muted">{plan.note}</p>
          {start.data && <div className="space-y-2 rounded-md border border-line p-2.5">
            <p className="text-[12px]">{action === "prepare_drafts" ? "Draft preparation" : "Task"}: <Badge tone={job.data?.status === "done" ? "ok" : job.data?.status === "failed" ? "bad" : "info"}>{job.data?.status ?? "queued"}</Badge>
              {job.data?.step && ` · ${job.data.step}`} · <Link className="text-accent hover:underline" to="/activity">Activity</Link></p>
            {job.data?.waiting_reason && <p className="text-[12px] text-warn">{job.data.waiting_reason}</p>}
            {job.data?.error && <p className="text-[12px] text-bad">{job.data.error}</p>}
            {job.data?.result?.message && <p className="text-[12px] text-muted">{job.data.result.message}</p>}
            {!!job.data?.result?.clips?.length && <ol className="space-y-1.5 text-[12px]">{job.data.result.clips.map((clip) => <li key={clip.clip_id} className="flex flex-wrap items-center gap-2 rounded border border-line bg-panel p-2">
              <span>#{clip.rank} · {clip.topic || "Clip candidate"} · score {clip.score.toFixed(0)}</span><Badge tone="ok">Draft ready</Badge>
              <Link className="ml-auto text-accent hover:underline" to={`/clips/${clip.clip_id}`}>Review draft</Link>
            </li>)}</ol>}
          </div>}
        </div>}
      </Panel>
      <Panel title="Permissions and limits"><ul className="space-y-2 text-[12px] text-muted">
        {Object.entries(skill.permissions).map(([key, value]) => <li key={key}><strong className="text-fg">{key.replaceAll("_", " ")}:</strong> {value}</li>)}
        {skill.approval_gates.map((gate) => <li key={gate}><Badge tone="warn">Approval</Badge> {gate}</li>)}
      </ul><p className="mt-3 text-[12px] text-faint">{skill.resource_policy}</p></Panel>
    </div>}
    {editorSkill && <Panel title={<span className="flex items-center gap-2"><Bot size={15}/>{editorSkill.name}<Badge tone="accent">v{editorSkill.version}</Badge></span>} className="mt-4">
      <p className="text-[13px] text-muted">{editorSkill.description} It works within Reze’s existing clip editor, campaign checks, render queue, and export flow.</p>
      <div className="mt-3 grid gap-4 md:grid-cols-2">
        <div><h3 className="text-[12px] font-medium text-fg">Approval gates</h3><ul className="mt-2 space-y-1.5 text-[12px] text-muted">
          {editorSkill.approval_gates.map((gate) => <li key={gate}><Badge tone="warn">Owner</Badge> {gate}</li>)}
        </ul><p className="mt-2 text-[11px] text-faint">{editorSkill.resource_policy}</p></div>
        <div><h3 className="text-[12px] font-medium text-fg">Available editing tools</h3><p className="mt-2 text-[12px] text-muted">{editorSkill.tools.join(" · ")}</p>
          <p className="mt-2 text-[11px] text-faint">No platform-account access or publishing. Start from a reviewed candidate to open the current editor workflow.</p></div>
      </div>
      {editorSkill.prompt && <details className="mt-4 rounded-md border border-line bg-raised p-3">
        <summary className="cursor-pointer text-[12px] font-medium text-accent">View registered skill definition</summary>
        <pre className="mt-3 max-h-[480px] overflow-auto whitespace-pre-wrap text-[11px] leading-relaxed text-muted">{editorSkill.prompt}</pre>
      </details>}
    </Panel>}
  </>;
}
