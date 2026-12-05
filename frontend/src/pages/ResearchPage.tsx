import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, ExternalLink, Search, TrendingUp, Upload } from "lucide-react";
import { api, type ProjectSummary } from "../api";
import { Badge, Button, ErrorState, InlineError, PageHeader, Panel, Spinner, Stat, inputCls } from "../ui";

type Platform = "tiktok" | "instagram_reels" | "facebook_reels";
const PLATFORMS: { id: Platform; label: string }[] = [
  { id: "tiktok", label: "TikTok" }, { id: "instagram_reels", label: "Instagram Reels" },
  { id: "facebook_reels", label: "Facebook Reels" },
];
type Status = { campaign_outcome_count: number; verdict_status: string; verdict_note: string };
type CampaignSummary = { project_id: string; campaign: string; platform: Platform; count: number; us_sample_count: number;
  median_total_views_7d: number | null; median_us_views_7d: number | null; linked_revisions: number };
type OutcomeSummary = { count: number; campaigns: CampaignSummary[]; note: string };
type ImportResponse = { imported: number; total: number };

const TEMPLATE = "post_id,post_url,title,published_at,clip_revision_id,format,total_views_7d,us_views_7d,us_avg_view_duration_seconds,us_avg_view_percentage,shares,saves,comments\n";
const fmt = (x: number | null | undefined) => x == null ? "—" : Math.round(x).toLocaleString();
const platformLabel = (id: Platform) => PLATFORMS.find((p) => p.id === id)?.label ?? id;
const searchDomains: Record<Platform, string> = {
  tiktok: "tiktok.com", instagram_reels: "instagram.com/reel", facebook_reels: "facebook.com/reel",
};

function publicSearchUrl(query: string, platform: Platform) {
  const url = new URL("https://www.google.com/search");
  url.searchParams.set("q", `site:${searchDomains[platform]} ${query.trim()}`);
  url.searchParams.set("gl", "us");
  url.searchParams.set("hl", "en");
  return url.toString();
}

function downloadTemplate() {
  const url = URL.createObjectURL(new Blob([TEMPLATE], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a"); a.href = url; a.download = "reze-campaign-performance-template.csv"; a.click(); URL.revokeObjectURL(url);
}

export function ResearchPage() {
  const qc = useQueryClient();
  const status = useQuery({ queryKey: ["research-status"], queryFn: () => api.get<Status>("/research/status") });
  const summary = useQuery({ queryKey: ["campaign-performance"], queryFn: () => api.get<OutcomeSummary>("/research/outcomes/summary") });
  const projects = useQuery({ queryKey: ["research-projects"], queryFn: () => api.get<{ total: number; items: ProjectSummary[] }>("/workspace/projects?limit=200") });
  const [projectId, setProjectId] = useState("");
  const [searchPlatform, setSearchPlatform] = useState<Platform>("tiktok");
  const [importPlatform, setImportPlatform] = useState<Platform>("tiktok");
  const [query, setQuery] = useState("");
  const [fileName, setFileName] = useState("");
  const [csvText, setCsvText] = useState("");
  const imported = useMutation({ mutationFn: () => api.post<ImportResponse>("/research/outcomes/import", { project_id: projectId, platform: importPlatform, csv_text: csvText }),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["campaign-performance"] }); void qc.invalidateQueries({ queryKey: ["research-status"] }); } });

  if (status.isLoading || summary.isLoading || projects.isLoading) return <Spinner label="Loading campaign research…"/>;
  if (status.error || summary.error || projects.error) return <ErrorState error={status.error ?? summary.error ?? projects.error}
    retry={() => { void status.refetch(); void summary.refetch(); void projects.refetch(); }} />;
  const st = status.data!; const hist = summary.data!; const campaignList = projects.data!.items;

  return <>
    <PageHeader title="Campaign research" subtitle="Use Whop campaign projects, find public references, and compare your TikTok and Reels results." />
    <div className="grid gap-3 sm:grid-cols-3">
      <Stat label="Campaign posts tracked" value={hist.count.toLocaleString()} hint="Imported from your own platform or campaign exports" />
      <Stat label="Campaigns with results" value={new Set(hist.campaigns.map((x) => x.project_id)).size.toLocaleString()} hint="Grouped by your local Whop campaign project" />
      <Stat label="Audience verdict" value="Not calibrated" hint={st.verdict_note} />
    </div>

    <div className="mt-4 grid gap-4 xl:grid-cols-[minmax(0,1.1fr)_minmax(360px,.9fr)]">
      <Panel title="Find public clip references" actions={<Badge tone="ok">Free browser search</Badge>}>
        <p className="mb-3 text-[12px] text-muted">Builds a U.S.-localized Google search for public posts on one platform. Reze opens the results in your browser and does not collect them.</p>
        <div className="grid gap-2 sm:grid-cols-[1fr_180px]">
          <input className={inputCls} value={query} maxLength={120} minLength={2} placeholder="Niche, topic, or clip idea" onChange={(e) => setQuery(e.target.value)} />
          <select className={inputCls} value={searchPlatform} onChange={(e) => setSearchPlatform(e.target.value as Platform)}>
            {PLATFORMS.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
          </select>
        </div>
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <a href={query.trim().length >= 2 ? publicSearchUrl(query, searchPlatform) : undefined} target="_blank" rel="noreferrer"
            aria-disabled={query.trim().length < 2}
            onClick={(e) => { if (query.trim().length < 2) e.preventDefault(); }}
            className={`inline-flex h-8 items-center gap-1.5 rounded-md border px-3 text-[13px] font-medium transition-colors ${query.trim().length >= 2 ? "border-accent bg-accent text-white hover:bg-accent/90" : "cursor-not-allowed border-line bg-raised text-faint"}`}>
            <Search size={14}/>Open free web search<ExternalLink size={13}/>
          </a>
        </div>
        <p className="mt-2 text-[11px] text-faint">Uses your normal browser; Reze makes no search API call or API charge. The search phrase goes directly to Google. U.S. localization is a search preference, not proof of a creator’s U.S. audience.</p>
      </Panel>

      <Panel title="Import campaign results">
        <p className="mb-3 text-[12px] text-muted">Import your own TikTok, Instagram, or Facebook analytics/export data. Select the local Reze project for the matching Whop campaign.</p>
        <div className="grid gap-2 sm:grid-cols-2">
          <select className={inputCls} value={projectId} onChange={(e) => setProjectId(e.target.value)}>
            <option value="">Choose campaign project</option>{campaignList.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
          <select className={inputCls} value={importPlatform} onChange={(e) => setImportPlatform(e.target.value as Platform)}>
            {PLATFORMS.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
          </select>
        </div>
        <div className="mt-3 flex flex-wrap gap-2">
          <Button icon={<Download size={14}/>} onClick={downloadTemplate}>Download CSV template</Button>
          <label className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-md border border-line bg-raised px-3 text-[13px] text-fg hover:bg-hover">
            <Upload size={14}/> Choose CSV<input className="sr-only" type="file" accept=".csv,text/csv" onChange={async (e) => {
              const f = e.target.files?.[0]; if (!f) return;
              setFileName(f.name); setCsvText(await f.text()); e.target.value = "";
            }}/>
          </label>
          {csvText && <Button variant="primary" disabled={!projectId} busy={imported.isPending} onClick={() => imported.mutate()}>Import {fileName}</Button>}
        </div>
        <InlineError error={imported.error}/>
        {imported.data && <p className="mt-2 text-[12px] text-ok">Stored {imported.data.imported} rows locally. {imported.data.total} supported-platform posts are now tracked.</p>}
        <p className="mt-3 text-[11px] text-faint">Required: post_id, title, published_at, total_views_7d. Add us_views_7d when your own export provides it. Optional clip_revision_id links the post to the exact Reze edit.</p>
        <div className="mt-4 border-t border-line pt-3">
          <div className="flex items-center gap-2 text-[13px] font-medium"><TrendingUp size={14} className="text-accent"/>Your campaign history</div>
          {hist.campaigns.length ? <div className="mt-2 space-y-2">{hist.campaigns.map((item) => <div key={`${item.project_id}:${item.platform}`} className="rounded-md border border-line p-2.5 text-[12px]">
            <div className="flex flex-wrap justify-between gap-2"><span className="font-medium text-fg">{item.campaign}</span><Badge>{platformLabel(item.platform)}</Badge></div>
            <div className="mt-1 text-muted">{item.count} posts · median 7-day views {fmt(item.median_total_views_7d)} · U.S. views {fmt(item.median_us_views_7d)} ({item.us_sample_count} with U.S. data) · {item.linked_revisions} revision links</div>
          </div>)}</div>
            : <p className="mt-2 text-[12px] text-faint">No campaign results yet. Import an export to start a local history.</p>}
          <p className="mt-2 text-[11px] text-faint">{hist.note} Reze shows no odds until outcomes are linked to candidate decisions and a model passes a held-out evaluation.</p>
        </div>
      </Panel>
    </div>
    <Panel title="What these signals mean" className="mt-4">
      <ul className="grid gap-2 text-[12px] text-muted md:grid-cols-3">
        <li><Badge tone="info">Public web</Badge><p className="mt-1">Search opens in your browser. Reze does not fetch or store results, and search ranking cannot verify success or U.S. audience.</p></li>
        <li><Badge tone="accent">Whop campaign</Badge><p className="mt-1">Only the phrase you enter is sent to Google after you click. Keep private campaign terms out of the search box.</p></li>
        <li><Badge tone="ok">Your results</Badge><p className="mt-1">Your own platform exports can show campaign and U.S. outcomes. Reze can compare these after enough revision-linked examples exist.</p></li>
      </ul>
    </Panel>
  </>;
}
