// Shared UI building blocks. Small on purpose: plain elements with consistent tokens, no component library.
import { useEffect, useRef, useState, type ReactNode, type ButtonHTMLAttributes } from "react";
import { AlertTriangle, Loader2, Upload } from "lucide-react";
import { ApiError } from "../api";

type Variant = "default" | "primary" | "ghost" | "danger";

const VARIANTS: Record<Variant, string> = {
  default: "bg-raised border border-line hover:bg-hover hover:border-line-strong text-fg",
  primary: "bg-gradient-to-b from-[#b33b5e] to-[#7e1f3b] text-accent-fg border border-white/10 shadow-[0_6px_20px_-8px_rgba(150,30,65,0.8)] hover:brightness-110 font-medium",
  ghost: "text-muted hover:text-fg hover:bg-hover",
  danger: "bg-raised border border-line text-bad hover:bg-bad/10 hover:border-bad/40",
};

// type="button" by default: a button inside a form never submits it by accident; submit buttons say type="submit".
export function Button({ variant = "default", icon, children, className = "", busy, ...rest }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; icon?: ReactNode; busy?: boolean }) {
  // A double-click fires twice before React re-renders `busy`; drop the repeat (and its form submit).
  const last = useRef(-Infinity);
  return (
    <button
      type="button"
      {...rest}
      onClick={(e) => {
        if (e.timeStamp - last.current < 600) { e.preventDefault(); return; }
        last.current = e.timeStamp;
        rest.onClick?.(e);
      }}
      disabled={rest.disabled || busy}
      className={`inline-flex h-8 items-center gap-1.5 whitespace-nowrap rounded-md px-3 text-[13px] transition-all duration-200 ease-out
        disabled:pointer-events-none disabled:opacity-40 ${VARIANTS[variant]} ${className}`}
    >
      {busy ? <Loader2 size={14} className="animate-spin" /> : icon}
      {children}
    </button>
  );
}

const VIDEO_ACCEPT = ".mp4,.mov,.mkv,.webm,.m4v,.avi";
const VIDEO_EXTENSIONS = new Set(VIDEO_ACCEPT.split(","));

export function VideoDropzone({ onFile, busy = false, disabled = false, detail = "MP4, MOV, MKV, WebM, M4V or AVI" }:
  { onFile: (file: File) => void; busy?: boolean; disabled?: boolean; detail?: string }) {
  const input = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState("");
  const receive = (file?: File) => {
    setDragging(false);
    if (!file) return;
    if (!VIDEO_EXTENSIONS.has(`.${file.name.split(".").pop()?.toLowerCase() ?? ""}`)) {
      setError("Choose a supported video file.");
      return;
    }
    setError("");
    onFile(file);
  };
  return <div onDragEnter={(e) => { e.preventDefault(); if (!disabled && !busy) setDragging(true); }}
    onDragOver={(e) => { e.preventDefault(); e.dataTransfer.dropEffect = "copy"; }}
    onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDragging(false); }}
    onDrop={(e) => { e.preventDefault(); if (!disabled && !busy) receive(e.dataTransfer.files[0]); }}
    className={`rounded-md border border-dashed p-4 transition-colors ${dragging ? "border-accent bg-accent/10" : "border-line bg-raised"} ${disabled || busy ? "opacity-50" : ""}`}>
    <input ref={input} className="hidden" type="file" accept={VIDEO_ACCEPT} disabled={disabled || busy}
      onChange={(e) => { receive(e.target.files?.[0]); e.target.value = ""; }} />
    <div className="flex flex-wrap items-center justify-center gap-3 text-center">
      <Upload size={18} className="text-accent" />
      <div className="text-left">
        <p className="text-[13px] font-medium">{dragging ? "Drop video to import" : "Drag a video here"}</p>
        <p className="text-[11px] text-faint">{detail}</p>
      </div>
      <span className="text-[12px] text-faint">or</span>
      <Button type="button" disabled={disabled || busy} busy={busy} onClick={() => input.current?.click()}>
        {busy ? "Uploading…" : "Browse files"}
      </Button>
    </div>
    {error && <p role="alert" className="mt-2 text-center text-[12px] text-bad">{error}</p>}
  </div>;
}

export function IconButton({ label, children, className = "", ...rest }:
  ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return (
    <button {...rest} aria-label={label} title={label}
            className={`inline-flex h-8 w-8 items-center justify-center rounded-md text-muted transition-colors duration-200 hover:bg-hover
              hover:text-fg disabled:opacity-40 ${className}`}>
      {children}
    </button>
  );
}

export const inputCls = "h-8 rounded-md border border-line bg-panel px-2.5 text-[13px] text-fg outline-none " +
  "placeholder:text-faint focus:border-accent/70";

export function Panel({ title, actions, children, className = "", pad = true }:
  { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string; pad?: boolean }) {
  return (
    <section className={`editorial-panel rounded-xl border border-line/80 bg-panel/75 ${className}`}>
      {(title || actions) && (
        <header className="flex min-h-11 flex-wrap items-center justify-between gap-2 border-b border-line/80 px-4 py-2.5">
          <h2 className="text-[13px] font-medium tracking-wide text-fg">{title}</h2>
          <div className="flex items-center gap-1">{actions}</div>
        </header>
      )}
      <div className={pad ? "p-4 sm:p-5" : ""}>{children}</div>
    </section>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
      <div className="min-w-0">
        <h1 className="truncate font-serif text-[26px] font-medium tracking-tight">{title}</h1>
        {subtitle && <p className="mt-1 max-w-3xl text-[13px] leading-relaxed text-muted">{subtitle}</p>}
      </div>
      <div className="flex flex-wrap items-center gap-2">{actions}</div>
    </div>
  );
}

const TONES = {
  neutral: "bg-raised text-muted border-line",
  ok: "bg-ok/10 text-ok border-ok/25",
  warn: "bg-warn/10 text-warn border-warn/25",
  bad: "bg-bad/10 text-bad border-bad/25",
  info: "bg-info/10 text-info border-info/25",
  accent: "bg-accent/10 text-accent border-accent/25",
};
export type Tone = keyof typeof TONES;

export function Badge({ tone = "neutral", children, title }: { tone?: Tone; children: ReactNode; title?: string }) {
  return (
    <span title={title} className={`inline-flex h-5 items-center rounded-sm border px-1.5 text-[11px] font-medium ${TONES[tone]}`}>
      {children}
    </span>
  );
}

export function Spinner({ label }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 py-8 text-[13px] text-muted">
      <Loader2 size={16} className="animate-spin" /> {label ?? "Loading…"}
    </div>
  );
}

export function EmptyState({ icon, title, children, action }:
  { icon?: ReactNode; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 px-6 py-12 text-center">
      {icon && <div className="text-faint">{icon}</div>}
      <p className="font-medium">{title}</p>
      {children && <div className="max-w-md text-[13px] text-muted">{children}</div>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

export function ErrorState({ error, retry }: { error: unknown; retry?: () => void }) {
  const e = error as ApiError;
  const offline = e instanceof TypeError || e?.message === "Failed to fetch";
  return (
    <div className="flex items-start gap-3 rounded-md border border-bad/30 bg-bad/5 p-4 text-[13px]">
      <AlertTriangle size={16} className="mt-0.5 shrink-0 text-bad" />
      <div className="flex-1">
        <p className="text-fg">{offline ? "Can't reach Reze's backend." : e?.message ?? String(error)}</p>
        {offline && <p className="mt-1 text-muted">Start it with the "Reze" desktop shortcut.</p>}
      </div>
      {retry && <Button onClick={retry}>Retry</Button>}
    </div>
  );
}

export function InlineError({ error }: { error: unknown }) {
  if (!error) return null;
  return <p className="text-[13px] text-bad">{(error as ApiError).message ?? String(error)}</p>;
}

/** Modal confirmation for destructive or hard-to-undo actions. Enter confirms, Escape cancels. */
export function ConfirmDialog({ open, title, body, confirmLabel, danger, onConfirm, onCancel, busy }:
  { open: boolean; title: string; body: ReactNode; confirmLabel: string; danger?: boolean;
    onConfirm: () => void; onCancel: () => void; busy?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog ref={ref} onCancel={(e) => { e.preventDefault(); onCancel(); }}
            className="m-auto w-[420px] rounded-md border border-line bg-panel p-0 text-fg backdrop:bg-black/60">
      <div className="p-5">
        <h3 className="text-[15px] font-semibold">{title}</h3>
        <div className="mt-2 text-[13px] text-muted">{body}</div>
      </div>
      <div className="flex justify-end gap-2 border-t border-line px-5 py-3">
        <Button variant="ghost" onClick={onCancel}>Cancel</Button>
        <Button variant={danger ? "danger" : "primary"} onClick={onConfirm} busy={busy} autoFocus>{confirmLabel}</Button>
      </div>
    </dialog>
  );
}

export function Stat({ label, value, hint }: { label: string; value: ReactNode; hint?: string }) {
  return (
    <div className="rounded-md border border-line bg-panel px-4 py-3" title={hint}>
      <div className="text-[12px] text-muted">{label}</div>
      <div className="tabular mt-1 text-2xl font-semibold tracking-tight">{value}</div>
    </div>
  );
}

export function Kbd({ children }: { children: ReactNode }) {
  return <kbd className="rounded-sm border border-line bg-raised px-1 text-[11px] text-muted">{children}</kbd>;
}

/** Progress bar only when the backend reports a meaningful fraction; otherwise an indeterminate stripe. */
export function Progress({ value }: { value: number | null }) {
  return (
    <div className="h-1 w-full overflow-hidden rounded-full bg-raised">
      {value == null ? <div className="h-full w-1/3 animate-pulse bg-accent/60" />
        : <div className="h-full bg-accent transition-[width] duration-300" style={{ width: `${Math.round(value * 100)}%` }} />}
    </div>
  );
}
