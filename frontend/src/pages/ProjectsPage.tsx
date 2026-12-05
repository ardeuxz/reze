import { useEffect, useRef, useState } from "react";
import { useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Archive, FolderPlus, Search } from "lucide-react";
import { ago, api, type Project, type ProjectSummary } from "../api";
import { Badge, Button, EmptyState, ErrorState, InlineError, PageHeader, Panel, Spinner, inputCls } from "../ui";

const PAGE = 30;

export function ProjectsPage() {
  const qc = useQueryClient();
  const nav = useNavigate();
  const [params, setParams] = useSearchParams();
  const [search, setSearch] = useState("");
  const [archived, setArchived] = useState(false);
  const [name, setName] = useState("");
  const newRef = useRef<HTMLInputElement>(null);
  const creating = params.get("new") === "1";
  useEffect(() => { if (creating) newRef.current?.focus(); }, [creating]);

  const list = useInfiniteQuery({
    queryKey: ["projects", search, archived],
    initialPageParam: 0,
    queryFn: ({ pageParam }) => api.get<{ total: number; items: ProjectSummary[] }>(
      `/workspace/projects?limit=${PAGE}&offset=${pageParam}&include_archived=${archived}` +
      (search ? `&q=${encodeURIComponent(search)}` : "")),
    getNextPageParam: (last, pages) => {
      const loaded = pages.reduce((n, p) => n + p.items.length, 0);
      return loaded < last.total ? loaded : undefined;
    },
  });
  const create = useMutation({
    mutationFn: () => api.post<Project>("/projects", { name: name.trim() }),
    onSuccess: (p) => { qc.invalidateQueries({ queryKey: ["projects"] }); nav(`/projects/${p.id}`); },
  });
  const items = list.data?.pages.flatMap((p) => p.items) ?? [];
  const total = list.data?.pages[0]?.total ?? 0;

  return (
    <>
      <PageHeader title="Projects" subtitle={list.data ? `${total} ${archived ? "including archived" : "active"}` : undefined}
        actions={!creating && <Button variant="primary" icon={<FolderPlus size={15} />} onClick={() => setParams({ new: "1" })}>New project</Button>} />

      {creating && (
        <Panel className="mb-4">
          <form className="flex items-center gap-2" onSubmit={(e) => { e.preventDefault(); if (name.trim()) create.mutate(); }}>
            <input ref={newRef} className={`${inputCls} flex-1`} value={name} onChange={(e) => setName(e.target.value)}
                   placeholder="Project name, e.g. Whop campaign – December podcast" maxLength={200} />
            <Button variant="primary" type="submit" disabled={!name.trim()} busy={create.isPending}>Create</Button>
            <Button variant="ghost" type="button" onClick={() => { setParams({}); setName(""); }}>Cancel</Button>
          </form>
          <div className="mt-2"><InlineError error={create.error} /></div>
        </Panel>
      )}

      <div className="mb-3 flex items-center gap-2">
        <div className="relative flex-1">
          <Search size={14} className="absolute top-1/2 left-2.5 -translate-y-1/2 text-faint" />
          <input className={`${inputCls} w-full pl-8`} placeholder="Search projects" value={search}
                 onChange={(e) => setSearch(e.target.value)} />
        </div>
        <label className="flex items-center gap-2 text-[13px] text-muted">
          <input type="checkbox" checked={archived} onChange={(e) => setArchived(e.target.checked)} /> Show archived
        </label>
      </div>

      {list.isLoading ? <Spinner /> : list.error ? <ErrorState error={list.error} retry={() => list.refetch()} /> : (
        <Panel pad={false}>
          {items.length === 0 ? (
            <EmptyState icon={<FolderPlus size={22} />} title={search ? "No matching projects" : "No projects yet"}
                        action={!search && <Button variant="primary" onClick={() => setParams({ new: "1" })}>Create a project</Button>} />
          ) : (
            <table className="w-full text-[13px]">
              <thead className="border-b border-line text-left text-[12px] text-muted">
                <tr>
                  <th className="px-4 py-2 font-normal">Name</th>
                  <th className="px-4 py-2 text-right font-normal">Videos</th>
                  <th className="px-4 py-2 text-right font-normal">Candidates</th>
                  <th className="px-4 py-2 text-right font-normal">Approved</th>
                  <th className="px-4 py-2 font-normal">Status</th>
                  <th className="px-4 py-2 text-right font-normal">Last activity</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {items.map((p) => (
                  <tr key={p.id} className="cursor-pointer hover:bg-hover" onClick={() => nav(`/projects/${p.id}`)}>
                    <td className="px-4 py-2.5"><Link to={`/projects/${p.id}`} className="hover:underline">{p.name}</Link></td>
                    <td className="tabular px-4 text-right">{p.source_count}</td>
                    <td className="tabular px-4 text-right">{p.candidate_count}</td>
                    <td className="tabular px-4 text-right">{p.accepted_count}</td>
                    <td className="px-4">
                      {p.status === "archived" ? <Badge><Archive size={11} className="mr-1" />archived</Badge>
                        : p.active_jobs > 0 ? <Badge tone="accent">processing</Badge> : <span className="text-faint">–</span>}
                    </td>
                    <td className="px-4 text-right text-faint">{ago(p.last_activity_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {list.hasNextPage && (
            <div className="border-t border-line p-2 text-center">
              <Button variant="ghost" busy={list.isFetchingNextPage} onClick={() => list.fetchNextPage()}>Load more</Button>
            </div>
          )}
        </Panel>
      )}
    </>
  );
}
