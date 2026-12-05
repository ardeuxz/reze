import { useQueries, useQuery } from "@tanstack/react-query";
import { api, type Clip, type Project } from "../api";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Spinner } from "../ui";

export function RendersPage() {
  const projects = useQuery({ queryKey: ["projects"], queryFn: () => api.get<Project[]>("/projects") });
  const clipQueries = useQueries({ queries: (projects.data ?? []).map((p) => ({ queryKey: ["clips", p.id], queryFn: () => api.get<Clip[]>(`/projects/${p.id}/clips`),
    refetchInterval: (q: { state: { data?: Clip[] } }) => q.state.data?.some((clip: Clip) => clip.renders.some((r) => ["queued", "running", "waiting"].includes(r.status))) ? 1500 : false })) });
  if (projects.isLoading) return <Spinner/>;
  if (projects.error) return <ErrorState error={projects.error}/>;
  const clips = clipQueries.flatMap((q) => q.data ?? []).flatMap((clip) => clip.renders.map((render) => ({clip,render})))
    .filter(({clip,render})=>render.kind === "final" && clip.candidate_status !== "rejected"); // rejected clips cannot be downloaded
  const completed = clips.filter(({render})=>render.status === "done");
  const working = clips.filter(({render})=>render.status !== "done");
  const list = (items: typeof clips) => items.length ? <ul className="divide-y divide-line">{items.map(({clip,render})=><li key={render.id} className="flex items-center gap-3 px-4 py-3 text-[13px]">
    <div className="min-w-0 flex-1"><div className="truncate font-medium">{clip.clip_title || clip.project_name || "Clip"}</div>
      <div className="text-[11px] text-muted">{render.size_mb ? `${render.size_mb} MB · ` : ""}{new Date(render.created_at).toLocaleString()}</div></div>
    <Badge tone={render.status === "done" ? "ok" : render.status === "failed" ? "bad" : "info"}>{render.status === "done" ? "Completed" : render.status}</Badge>
    {render.status === "done" && <a className="text-accent hover:underline" href={`/api/v1/renders/${render.id}/file`} download>Download</a>}
  </li>)}</ul> : <EmptyState title="Nothing here yet"/>;
  return <><PageHeader title="Clip exports" subtitle="Final renders are grouped by state and named from their campaign."/>
    <div className="space-y-4"><Panel title={`Completed · ${completed.length}`} pad={false}>{list(completed)}</Panel>
      <Panel title={`Rendering or needs attention · ${working.length}`} pad={false}>{list(working)}</Panel></div>
  </>;
}
