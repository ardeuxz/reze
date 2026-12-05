import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { ArrowUpRight, BookOpenCheck, FileText, FolderOpen } from "lucide-react";
import { api, type ProjectSummary } from "../api";
import { EmptyState, ErrorState, PageHeader, Panel, Spinner } from "../ui";

export function BriefsPage() {
  const q = useQuery({ queryKey: ["projects", "briefs"], queryFn: () => api.get<{ items: ProjectSummary[] }>("/workspace/projects?limit=200") });
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorState error={q.error} retry={() => q.refetch()} />;
  const projects = q.data?.items ?? [];
  return <>
    <PageHeader title="Briefs & Rules" subtitle="Campaign requirements are stored with each local project and applied during clip review and compliance checks." />
    <Panel title="Campaign briefs" pad={false}>
      {projects.length === 0 ? <EmptyState icon={<BookOpenCheck size={22} />} title="No campaign projects yet">Create a project first, then add a PDF, DOCX, TXT, or Markdown campaign brief.</EmptyState> :
        <ul className="divide-y divide-line">{projects.map((p) => <li key={p.id}>
          <Link to={`/projects/${p.id}?tab=campaign`} className="flex min-w-0 flex-wrap items-center gap-3 px-4 py-4 transition-colors hover:bg-hover/60">
            <span className="grid h-10 w-10 shrink-0 place-items-center rounded-lg border border-line bg-white/[0.025] text-accent"><FileText size={18} /></span>
            <span className="min-w-0 flex-1"><span className="block truncate text-[14px] font-medium">{p.name}</span><span className="mt-0.5 block text-[11px] text-muted">{p.source_count} source videos · {p.candidate_count} candidates</span></span>
            <span className="inline-flex items-center gap-1 text-[12px] text-muted">Open brief rules <ArrowUpRight size={14} /></span>
          </Link>
        </li>)}</ul>}
    </Panel>
    <p className="mt-4 flex items-center gap-2 text-[11px] text-faint"><FolderOpen size={13} />Brief files and saved rules remain local to your Reze workspace.</p>
  </>;
}
