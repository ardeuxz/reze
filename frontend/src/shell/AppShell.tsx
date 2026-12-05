import type { ReactNode } from "react";
import { NavLink, Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Bot, Clapperboard, FolderOpen, Settings, Sparkles } from "lucide-react";
import { api } from "../api";
import { Progress } from "../ui";

const NAV = [
  { to: "/", label: "Create", detail: "Paste a link, get clips", icon: Sparkles, end: true },
  { to: "/renders", label: "Clips", detail: "Everything Reze rendered", icon: Clapperboard, end: false },
  { to: "/projects", label: "Projects", detail: "Videos, campaigns, review", icon: FolderOpen, end: false },
  { to: "/operator", label: "Ask Reze", detail: "Chat, batches, briefs", icon: Bot, end: false },
  { to: "/settings", label: "Settings", detail: "Styles & preferences", icon: Settings, end: false },
];
export function AppShell({ children }: { children: ReactNode }) {
  return (
    <div className="flex h-full">
      <aside className="flex w-[270px] shrink-0 flex-col border-r border-line/80 bg-[rgba(22,10,15,0.55)] backdrop-blur-2xl backdrop-saturate-150 max-[800px]:w-[220px] max-[640px]:w-[72px]">
        <Link to="/" className="flex h-16 items-center gap-3 border-b border-line px-4" title="Reze · local-first AI clipping studio">
          <img src="/api/v1/mascot/icon.png" alt="" className="h-10 w-10 rounded-xl border border-accent/25 bg-raised object-cover shadow-[0_4px_18px_rgba(150,30,65,0.28)]" />
          <span className="flex flex-col leading-tight max-[640px]:hidden"><span className="font-serif text-[19px] font-semibold tracking-wide text-fg">Reze</span><span className="mt-1 text-[9px] font-medium tracking-[0.12em] text-muted">YOUR AI CLIPPING COMPANION</span></span>
        </Link>
        <nav className="min-h-0 flex-1 overflow-y-auto px-2 py-4">
          <div className="flex flex-col gap-1">{NAV.map(({ to, label, detail, icon: Icon, end }) => (
            <NavLink key={to} to={to} end={end} title={`${label} · ${detail}`}
              className={({ isActive }) => `group flex min-h-11 items-center gap-2.5 rounded-xl px-2.5 py-1.5 text-[13px] transition-all duration-200 ease-out ${
                isActive ? "border border-accent/30 bg-accent/15 text-fg shadow-[inset_0_0_22px_rgba(194,74,108,0.08)]" : "border border-transparent text-muted hover:bg-white/[0.05] hover:text-fg"}`}>
              <Icon size={17} strokeWidth={1.75} className="shrink-0" />
              <span className="min-w-0 max-[640px]:hidden"><span className="block truncate">{label}</span><span className="block truncate text-[10px] text-faint">{detail}</span></span>
            </NavLink>
          ))}</div>
        </nav>
        <div className="mt-auto border-t border-line/80 p-3 max-[640px]:p-1"><ActivityStrip /></div>
      </aside>
      <main className="min-w-0 flex-1 overflow-y-auto">
        <div className="animate-in mx-auto max-w-[1600px] px-6 py-7 max-[640px]:px-4">{children}</div>
      </main>
    </div>
  );
}

export type MascotStatus = { state: string; busy: boolean; title: string; line: string; detail?: string;
                              progress: number | null; job_id?: string; active: boolean; color: string };

/** What Reze is doing, from /companion/status (real job state). Polls faster only while busy. */
export function useMascotStatus() {
  return useQuery({
    queryKey: ["mascot-status"],
    queryFn: () => api.get<MascotStatus>("/companion/status"),
    refetchInterval: (q) => (q.state.data?.busy ? 2000 : 8000),
  });
}

function ActivityStrip() {
  const q = useMascotStatus();
  if (q.error) return <p className="text-[12px] text-bad">Reze's backend isn't running</p>;
  const st = q.data;
  if (!st) return null;
  return (
    <Link to="/activity" className="flex min-w-0 items-center gap-2.5 rounded-xl border border-line bg-raised p-2 transition-colors hover:border-line-strong" title="Open Activity">
      <img src={`/api/v1/mascot/${st.state}.png`} alt="" className="h-10 w-10 shrink-0 rounded-lg border border-accent/20 bg-black/30 object-contain" />
      <div className="min-w-0 flex-1 space-y-1 max-[640px]:hidden">
        <div className={`truncate text-[12px] ${st.busy ? "text-accent" : "text-muted"}`}>{st.busy ? st.title : st.title === "Reze" ? "Idle" : st.title}</div>
        {st.active && <Progress value={st.progress} />}
        <div className="line-clamp-2 text-[11px] leading-snug text-faint">{st.line}</div>
      </div>
    </Link>
  );
}
