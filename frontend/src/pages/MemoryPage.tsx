import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Brain, Plus } from "lucide-react";
import { api } from "../api";
import { Badge, Button, ErrorState, InlineError, PageHeader, Panel, Spinner, inputCls } from "../ui";

type Note = { id: string; title: string; scope: string; category: string | null; project_id: string | null;
  body: string; updated_at: string; style_profile: Record<string, unknown> | null };

export function MemoryPage() {
  const qc = useQueryClient();
  const [title, setTitle] = useState(""); const [body, setBody] = useState("");
  const [category, setCategory] = useState("gaming"); const [rememberStyle, setRememberStyle] = useState(true);
  const notes = useQuery({ queryKey: ["operator-memory"], queryFn: () => api.get<Note[]>("/operator/memory/notes") });
  const save = useMutation({ mutationFn: () => api.post("/operator/memory/notes", {
    title, body, scope: "category", category,
    style_profile: rememberStyle && category === "gaming" ? {
      crop_mode: "center", caption_style: "word_pop", words_per_line: 3, caption_y: 0.62,
      hook_enabled: true, visual_only_captions: false, min_clip_s: 10, max_clip_s: 15,
      preserve_source_audio: true,
    } : null,
  }), onSuccess: () => { setTitle(""); setBody(""); qc.invalidateQueries({ queryKey: ["operator-memory"] }); } });
  if (notes.error) return <ErrorState error={notes.error}/>;
  return <><PageHeader title="Reze memory" subtitle="Confirmed notes are stored as ordinary Markdown in Reze’s local data folder. A saved category style profile affects new drafts; freeform notes remain reviewable context."/>
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <Panel title={<span className="flex items-center gap-2"><Brain size={15}/>Save a confirmed note</span>}>
        <div className="space-y-3">
          <label className="flex flex-col gap-1 text-[12px] text-muted">Category<select className={inputCls} value={category} onChange={(e) => setCategory(e.target.value)}>
            {[["gaming","Gaming"],["talking_head","Talking head"],["podcast","Podcast"],["documentary","Documentary"],["educational","Educational"],["entertainment","Entertainment"]].map(([v,l])=><option value={v} key={v}>{l}</option>)}
          </select></label>
          <label className="flex flex-col gap-1 text-[12px] text-muted">Title<input className={inputCls} value={title} onChange={(e)=>setTitle(e.target.value)} maxLength={120} placeholder="Gaming trailer format"/></label>
          <label className="flex flex-col gap-1 text-[12px] text-muted">What should Reze remember?<textarea className={`${inputCls} min-h-28`} value={body} onChange={(e)=>setBody(e.target.value)} maxLength={3000} placeholder="Describe a confirmed preference or correction…"/></label>
          {category === "gaming" && <label className="flex items-center gap-2 text-[12px] text-muted"><input type="checkbox" checked={rememberStyle} onChange={(e)=>setRememberStyle(e.target.checked)}/>Use the established 9:16 word-pop format for spoken gaming clips; center crop; preserve source audio.</label>}
          <p className="text-[11px] text-faint">Visual-only gaming clips omit captions and hooks. Campaign rules and owner approval still apply.</p>
          <Button variant="primary" icon={<Plus size={14}/>} disabled={title.trim().length<2 || body.trim().length<3} busy={save.isPending} onClick={()=>save.mutate()}>Save confirmed memory</Button>
          <InlineError error={save.error}/>
        </div>
      </Panel>
      <Panel title="Saved memory">
        {notes.isLoading ? <Spinner/> : !notes.data?.length ? <p className="text-[12px] text-muted">No confirmed notes yet.</p> :
          <div className="space-y-3">{notes.data.map((note)=><article key={note.id} className="rounded-lg border border-line bg-raised p-3">
            <div className="flex items-center gap-2"><h3 className="text-[13px] font-medium">{note.title}</h3><Badge>{note.scope}{note.category ? ` · ${note.category}` : ""}</Badge></div>
            <p className="mt-2 whitespace-pre-wrap text-[12px] text-muted">{note.body}</p>
            {note.style_profile && <p className="mt-2 text-[11px] text-faint">Active edit profile: {String(note.style_profile.crop_mode)} crop · {String(note.style_profile.caption_style)} · {String(note.style_profile.min_clip_s)}–{String(note.style_profile.max_clip_s)}s</p>}
          </article>)}</div>}
      </Panel>
    </div>
  </>;
}
