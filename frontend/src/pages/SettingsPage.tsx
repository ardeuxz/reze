import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api";
import { Badge, Button, ErrorState, InlineError, PageHeader, Panel, Spinner, inputCls } from "../ui";

type Prefs = { visible: boolean; collapsed: boolean; corner: string; show_when: string; x: number | null; y: number | null };
type EditingPrefs = { crop_mode: "face" | "center" | "manual"; caption_style: "word_pop" | "clean"; words_per_line: number;
  caption_y: number; loudness_lufs: number; avoid_burned_text: boolean };

function CompanionSettings() {
  const qc = useQueryClient();
  const prefs = useQuery({ queryKey: ["companion"], queryFn: () => api.get<Prefs>("/companion") });
  const art = useQuery({ queryKey: ["mascot-art"], queryFn: () => api.get<Record<string, string>>("/mascot") });
  const set = useMutation({ mutationFn: (b: object) => api.patch<Prefs>("/companion", b),
                            onSuccess: (p) => qc.setQueryData(["companion"], p) });
  if (!prefs.data) return <Spinner />;
  const p = prefs.data;
  const custom = Object.values(art.data ?? {}).filter((v) => v === "custom").length;
  return (
    <Panel title="Floating companion">
      <div className="space-y-3 text-[13px]">
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={p.visible} onChange={(e) => set.mutate({ visible: e.target.checked })} />
          Show Reze on the desktop
        </label>
        <div className="flex flex-wrap items-center gap-2">
          <span className="w-28 text-muted">When</span>
          <select className={inputCls} value={p.show_when} onChange={(e) => set.mutate({ show_when: e.target.value })}>
            <option value="working">Only while she's working</option>
            <option value="always">Always</option>
          </select>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="w-28 text-muted">Corner</span>
          <select className={inputCls} value={p.corner} onChange={(e) => set.mutate({ corner: e.target.value })}>
            {["top-left", "top-right", "bottom-left", "bottom-right"].map((c) => <option key={c} value={c}>{c.replace("-", " ")}</option>)}
          </select>
          <Button variant="ghost" onClick={() => set.mutate({ reset_position: true })}
                  title="Forget the dragged position and snap back to the corner">Reset position</Button>
        </div>
        <p className="text-[12px] text-faint">
          Drag her anywhere; the position is remembered. Changes apply within a few seconds.
          {p.x != null && ` Current position: ${p.x}, ${p.y}.`}
        </p>
        <div className="border-t border-line pt-3">
          <div className="flex items-center gap-2">
            <span className="text-muted">Art</span>
            <Badge tone={custom ? "accent" : "neutral"}>{custom ? `${custom} custom pose${custom > 1 ? "s" : ""}` : "default placeholder"}</Badge>
          </div>
          <div className="mt-2 flex flex-wrap gap-2">
            {Object.keys(art.data ?? {}).filter((k) => k !== "icon").map((k) => (
              <div key={k} className="flex w-16 flex-col items-center gap-1" title={`${k}.png (${art.data?.[k]})`}>
                <img src={`/api/v1/mascot/${k}.png`} alt="" className="h-12 w-12 object-contain" />
                <span className="text-[11px] text-faint">{k}</span>
              </div>
            ))}
          </div>
          <p className="mt-2 text-[12px] text-faint">Replace any pose by putting a PNG with the same name in assets\mascot\custom (see the README there).</p>
        </div>
        <InlineError error={set.error} />
      </div>
    </Panel>
  );
}

function EditingPreferences() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["editing-preferences"], queryFn: () => api.get<EditingPrefs>("/operator/preferences") });
  const [value, setValue] = useState<EditingPrefs | null>(null);
  useEffect(() => { if (q.data) setValue(q.data); }, [q.data]);
  const save = useMutation({ mutationFn: (b: EditingPrefs) => api.put<EditingPrefs>("/operator/preferences", b),
    onSuccess: (p) => qc.setQueryData(["editing-preferences"], p) });
  if (q.isLoading || !value) return <Panel title="Editing preferences"><Spinner/></Panel>;
  const p = value;
  const update = (changes: Partial<EditingPrefs>) => setValue({ ...p, ...changes });
  return <Panel title="Reze’s editing preferences"><div className="space-y-3 text-[13px]">
    <p className="text-[12px] text-muted">Saved on this device and applied when a new clip is created. Existing revisions stay unchanged.</p>
    <div className="flex flex-wrap items-center gap-2"><span className="w-36 text-muted">Default crop</span>
      <select className={inputCls} value={p.crop_mode} onChange={(e) => update({ crop_mode: e.target.value as EditingPrefs["crop_mode"] })}>
        <option value="face">Face-aware</option><option value="center">Center</option><option value="manual">Manual</option></select></div>
    <div className="flex flex-wrap items-center gap-2"><span className="w-36 text-muted">Caption style</span>
      <select className={inputCls} value={p.caption_style} onChange={(e) => update({ caption_style: e.target.value as EditingPrefs["caption_style"] })}>
        <option value="word_pop">Word pop</option><option value="clean">Clean</option></select></div>
    <div className="flex flex-wrap items-center gap-2"><span className="w-36 text-muted">Words per caption</span>
      <input className={inputCls} type="number" min={1} max={6} value={p.words_per_line} onChange={(e) => update({ words_per_line: Number(e.target.value) })}/></div>
    <div className="flex flex-wrap items-center gap-2"><span className="w-36 text-muted">Caption position</span>
      <input className={inputCls} type="number" min={0.1} max={0.9} step={0.01} value={p.caption_y} onChange={(e) => update({ caption_y: Number(e.target.value) })}/></div>
    <div className="flex flex-wrap items-center gap-2"><span className="w-36 text-muted">Target loudness (LUFS)</span>
      <input className={inputCls} type="number" min={-24} max={-9} value={p.loudness_lufs} onChange={(e) => update({ loudness_lufs: Number(e.target.value) })}/></div>
    <label className="flex items-center gap-2"><input type="checkbox" checked={p.avoid_burned_text} onChange={(e) => update({ avoid_burned_text: e.target.checked })}/>Avoid text already in footage</label>
    <Button variant="primary" busy={save.isPending} onClick={() => save.mutate(p)}>Save editing preferences</Button>
    <InlineError error={save.error}/>
  </div></Panel>;
}

export function SettingsPage() {
  const q = useQuery({ queryKey: ["status"], queryFn: () => api.get<any>("/system/status") });
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorState error={q.error} />;
  const s = q.data;
  const Row = ({ k, v, note }: { k: string; v: React.ReactNode; note?: string }) => (
    <div className="grid grid-cols-[220px_1fr] gap-4 border-b border-line py-2.5 text-[13px] last:border-0">
      <div className="text-muted">{k}</div><div>{v}{note && <div className="mt-0.5 text-[12px] text-faint">{note}</div>}</div>
    </div>
  );
  return (
    <>
      <PageHeader title="Settings" subtitle="Local processing, app, and editing defaults." />
      <div className="grid gap-5 lg:grid-cols-2">
        <Panel title="Transcription">
          <Row k="Whisper model" v={s.whisper_model} note="Approved after the Week 0 benchmark (fast, under 1 GB of GPU memory)." />
          <Row k="Precision" v={s.whisper_compute} />
          <Row k="Language" v="Chosen per video when importing" note="Auto-detect, English, Tagalog, or Taglish (prompted)." />
        </Panel>
        <Panel title="AI provider">
          <Row k="Moment ranking" v={<Badge tone="ok">Heuristic (local, free)</Badge>} />
          <Row k="Second opinion" v="Paste-in bridge to your own ChatGPT or Claude chat" note="No API key, no cost." />
          <Row k="API providers" v={<Badge>not configured</Badge>} note="Optional later. Keys would be stored on this machine only and never shown in the app." />
        </Panel>
        <Panel title="Performance">
          <Row k="Transcription needs" v={`${s.transcribe_min_free_ram_gb} GB free RAM to start`} note="Long videos are processed in 10-minute chunks." />
          <Row k="Renders need" v={`${s.render_min_free_ram_gb} GB free RAM to start`} />
          <Row k="Right now" v={`${s.free_ram_gb} GB free · ${s.disk_free_gb} GB disk free`} />
          <Row k="Heavy jobs" v="One at a time, below-normal CPU priority" />
        </Panel>
        <Panel title="Tools and storage">
          <Row k="FFmpeg" v={s.ffmpeg.ok ? <Badge tone="ok">ok</Badge> : <Badge tone="bad">problem</Badge>} note={s.ffmpeg.path} />
          <Row k="GPU encoder (NVENC)" v={s.ffmpeg.nvenc ? "available" : "not available"} />
          <Row k="Data folder" v={s.data_dir} note="Database, transcripts, previews, logs. Original videos stay where they are." />
          <Row k="Appearance" v="Dark · burgundy glass" />
        </Panel>
        <CompanionSettings />
        <EditingPreferences />
      </div>
    </>
  );
}
