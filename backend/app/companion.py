"""Reze's floating desktop companion: a lightweight animated mascot (tkinter, stdlib only).

Run: pythonw -m app.companion   (started and stopped by scripts/clipper.ps1)

- No card, text or progress bar: the character remains the whole widget, with small state-aware sparkles.
- Pose, accent colour and motion are derived from the backend's real job state. Idle breathing, task-specific
  movement, a short completion bounce, a brief error shake and drifting sleep marks use one low-cost timer.
- Animation runs only while the companion is visible; hiding or quitting never touches jobs.
- Click: open Reze. Drag: move, position remembered. Right-click: Open / Hide / Snap to corner / Quit companion.
- Never takes keyboard focus or appears in the taskbar. No added dependencies, browser engine or background worker.
"""
import json
import logging
import math
import os
import subprocess
import sys
import time
import tkinter as tk
import urllib.request
from logging.handlers import RotatingFileHandler
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.environ.get("CLIPPER_DATA_DIR", ROOT / "data"))
ART = ROOT / "assets" / "mascot"
API = "http://127.0.0.1:8765/api/v1"
PREFS_FILE = DATA / "companion.json"
DEFAULT_PREFS = {"visible": True, "collapsed": False, "x": None, "y": None, "corner": "top-left",
                 "show_when": "working", "done_seconds": 6}

KEY = "#010203"      # keyed-out colour: everything painted with it is transparent
RING = "#141218"     # thin dark ring so the dot reads on light and dark wallpapers
MASCOT_PX = 72       # target mascot height; art is downscaled by an integer factor to at most this
DOT = 10
PAD = 10
DRAG_THRESHOLD = 4
ANIMATION_ACTIVE_MS = 60
ANIMATION_IDLE_MS = 250  # idle breathing moves 1-2 px: 4 fps looks the same and halves idle CPU (was 110 ms, ~2%)
log = logging.getLogger("reze.companion")


def art(pose: str) -> Path | None:
    for folder in ("custom", "default"):
        p = ART / folder / f"{pose}.png"
        if p.is_file():
            return p
    return None


def load_prefs() -> dict:
    try:
        return {**DEFAULT_PREFS, **json.loads(PREFS_FILE.read_text(encoding="utf-8"))}
    except (OSError, ValueError):
        return dict(DEFAULT_PREFS)


def save_prefs(p: dict) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    tmp = PREFS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(p, indent=2), encoding="utf-8")
    tmp.replace(PREFS_FILE)


def fetch_status() -> dict | None:
    try:
        with urllib.request.urlopen(f"{API}/companion/status", timeout=1.5) as r:
            return json.load(r)
    except Exception:
        return None


def no_focus_tool_window(win: tk.Misc) -> None:
    """Windows: never activate on click, never show in the taskbar."""
    if sys.platform != "win32":
        return
    import ctypes
    user32 = ctypes.windll.user32
    hwnd = user32.GetParent(win.winfo_id()) or win.winfo_id()
    GWL_EXSTYLE, WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW, WS_EX_APPWINDOW = -20, 0x08000000, 0x00000080, 0x00040000
    style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, (style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW)


def mix(hex_a: str, hex_b: str, t: float) -> str:
    a = [int(hex_a[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(hex_b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(a, b))

def blink_visible(state: str, elapsed: float) -> bool:
    """Brief idle double-blink; working poses keep their eyes on the task."""
    if state not in ("waiting", "importing"):
        return False
    phase = max(0.0, elapsed) % 4.8
    return 4.05 <= phase < 4.2 or 4.32 <= phase < 4.47


def motion_offset(state: str, elapsed: float) -> tuple[float, float]:
    """Small bounded canvas offsets for each real companion state; elapsed resets on state changes."""
    t = max(0.0, elapsed)
    if state == "done":
        if t >= 1.25:
            return 0.0, 0.0
        envelope = 1.0 - t / 1.25
        return 0.0, -abs(math.sin(t * math.pi * 2.4)) * 7.0 * envelope
    if state == "error":
        if t >= 0.8:
            return 0.0, math.sin(t * 1.6) * 0.45
        envelope = 1.0 - t / 0.8
        return math.sin(t * 46.0) * 4.0 * envelope, math.sin(t * 23.0) * 1.1 * envelope
    if state == "paused":
        return math.sin(t * 1.5) * 0.45, math.sin(t * 1.8) * 1.2
    if state in ("running", "thinking"):
        return math.sin(t * 8.5) * 0.7, abs(math.sin(t * 7.0)) * 2.2
    if state == "editing":
        return math.sin(t * 7.0) * 1.3, math.sin(t * 4.5) * 1.2
    if state == "writing":
        return math.sin(t * 9.0) * 1.1, abs(math.sin(t * 8.0)) * 1.7
    if state == "rendering":
        return math.sin(t * 1.3) * 0.55, math.sin(t * 4.2) * 1.8
    if state == "importing":
        return math.sin(t * 3.5) * 0.9, abs(math.sin(t * 5.5)) * 2.0
    return math.sin(t * 0.9) * 0.7, math.sin(t * 2.0) * 1.8


class Companion:
    def __init__(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.configure(bg=KEY)
        if sys.platform == "win32":
            self.root.attributes("-transparentcolor", KEY)
        self.canvas = tk.Canvas(self.root, bg=KEY, highlightthickness=0, bd=0)
        self.canvas.pack()
        self.prefs = load_prefs()
        self.status: dict | None = None
        self.images: dict[str, tk.PhotoImage] = {}
        self.art_mtime: dict[str, float] = {}
        self.shown = False
        self.last_seen_backend = time.time()
        self._press_at = None
        self._dragging = False
        self._pulse_job = None
        self._pulse_t = 0.0
        self.dot_id = None
        self._animation_job = None
        self._animation_started = time.monotonic()
        self._image_id = None
        self._image_center = (0, 0)
        self._sparkle_ids = []
        self._zzz_ids = []
        self._blink_ids = []
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._motion)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.canvas.bind("<Button-3>", self._menu)
        self.menu = tk.Menu(self.root, tearoff=0)
        self.menu.add_command(label="Open Reze", command=self._open_app)
        self.menu.add_command(label="Hide", command=self._hide)
        corners = tk.Menu(self.menu, tearoff=0)
        for c in ("top-left", "top-right", "bottom-left", "bottom-right"):
            corners.add_command(label=c.replace("-", " ").capitalize(), command=lambda c=c: self._snap(c))
        self.menu.add_cascade(label="Snap to corner", menu=corners)
        self.menu.add_separator()
        self.menu.add_command(label="Quit companion", command=self.root.destroy)
        self.root.after(100, self.tick)

    # ---------- images ----------
    def image(self, pose: str) -> tk.PhotoImage | None:
        p = art(pose) or art("waiting")
        if p is None:
            return None
        mtime = p.stat().st_mtime
        if pose in self.images and self.art_mtime.get(pose) == mtime:
            return self.images[pose]
        try:
            img = tk.PhotoImage(file=str(p))
        except tk.TclError:
            log.warning("cannot read %s (PNG expected)", p)
            return None
        f = max(1, math.ceil(max(img.width(), img.height()) / MASCOT_PX))
        if f > 1:
            img = img.subsample(f, f)  # integer downscale (tk has no smooth resize): supply art near 72 or 144 px
        self.images[pose], self.art_mtime[pose] = img, mtime
        return img

    # ---------- drawing: the mascot, tiny state effects and the live status dot ----------
    def draw(self) -> None:
        c, st = self.canvas, self.status or {}
        c.delete("all")
        state = st.get("state", "waiting")
        self._animation_started = time.monotonic()
        img = self.image(state)
        w = (img.width() if img else MASCOT_PX) + 2 * PAD
        h = (img.height() if img else MASCOT_PX) + 2 * PAD
        c.config(width=w, height=h)
        self._image_center = (w // 2, h // 2)
        self._image_id = c.create_image(*self._image_center, image=img) if img else None

        # Two small twinkles make the idle and working poses feel alive without a heavy animation asset.
        self._sparkle_ids = []
        for x, y, phase in ((PAD - 1, h // 2 - 17, 0.0), (w - PAD + 1, h // 2 - 24, 2.0)):
            horizontal = c.create_line(x - 2, y, x + 2, y, fill=KEY, width=1)
            vertical = c.create_line(x, y - 2, x, y + 2, fill=KEY, width=1)
            self._sparkle_ids.append((horizontal, vertical, x, y, phase))

        self._zzz_ids = []
        if state == "paused":
            self._zzz_ids = [
                c.create_text(w - 31, 17, text="z", fill=KEY, font=("Segoe UI", 8, "bold")),
                c.create_text(w - 19, 10, text="z", fill=KEY, font=("Segoe UI", 10, "bold")),
            ]

        self._blink_ids = []
        if state in ("waiting", "importing"):
            eye_y = self._image_center[1] + 1
            for eye_x in (self._image_center[0] - 7, self._image_center[0] + 7):
                self._blink_ids.append(c.create_line(
                    eye_x - 3, eye_y + 1, eye_x, eye_y - 0.5, eye_x + 3, eye_y + 1,
                    fill=KEY, width=3, smooth=True, splinesteps=8, capstyle=tk.ROUND,
                ))

        x, y = w - PAD - DOT, h - PAD - DOT
        c.create_oval(x - 2, y - 2, x + DOT + 2, y + DOT + 2, fill=RING, outline="")
        self.dot_id = c.create_oval(x, y, x + DOT, y + DOT, fill=st.get("color", "#8b8794"), outline="")
        self._restart_pulse()

    def _start_animation(self):
        if self.shown and self._animation_job is None:
            self._animate()

    def _stop_animation(self):
        if self._animation_job is not None:
            try:
                self.root.after_cancel(self._animation_job)
            except tk.TclError:
                pass
            self._animation_job = None

    def _animate(self):
        self._animation_job = None
        if not self.shown:
            return
        st = self.status or {}
        state = st.get("state", "waiting")
        elapsed = max(0.0, time.monotonic() - self._animation_started)
        dx, dy = motion_offset(state, elapsed)
        if self._image_id is not None:
            self.canvas.coords(self._image_id, self._image_center[0] + dx, self._image_center[1] + dy)

        accent = st.get("color", "#bd82e8")
        for horizontal, vertical, x, y, phase in self._sparkle_ids:
            pulse = (math.sin(elapsed * 3.2 + phase) + 1.0) / 2.0
            drift = math.sin(elapsed * 1.4 + phase) * 1.5
            color = mix(KEY, accent, 0.12 + pulse * 0.88)
            self.canvas.coords(horizontal, x - 2.5, y + drift, x + 2.5, y + drift)
            self.canvas.coords(vertical, x, y - 2.5 + drift, x, y + 2.5 + drift)
            # Only the exact KEY colour is transparent: near-KEY shades show as dark specks, so hide the faint end.
            vis = "normal" if pulse > 0.2 else "hidden"
            self.canvas.itemconfigure(horizontal, fill=color, width=0.7 + pulse * 0.8, state=vis)
            self.canvas.itemconfigure(vertical, fill=color, width=0.7 + pulse * 0.8, state=vis)

        for index, item in enumerate(self._zzz_ids):
            rise = (elapsed * 9.0 + index * 8.0) % 18.0
            pulse = (math.sin(elapsed * 2.4 + index) + 1.0) / 2.0
            self.canvas.coords(item, self._image_center[0] + 20 + index * 7, 26 - rise)
            self.canvas.itemconfigure(item, fill=mix(KEY, "#c99be7", 0.25 + pulse * 0.75))

        blink = blink_visible(state, elapsed)
        for item in self._blink_ids:
            self.canvas.itemconfigure(item, fill="#24162e" if blink else KEY)

        delay = ANIMATION_ACTIVE_MS if st.get("busy") and st.get("active") else ANIMATION_IDLE_MS
        self._animation_job = self.root.after(delay, self._animate)

    def _restart_pulse(self):
        if self._pulse_job:
            self.root.after_cancel(self._pulse_job)
            self._pulse_job = None
        if (self.status or {}).get("active") and self.shown:
            self._pulse_t = 0.0
            self._pulse()

    def _pulse(self):
        """Slow 2.4 s breathe between full colour and 45% toward the ring colour. ~12 redraws per second of one oval."""
        if not self.dot_id or not (self.status or {}).get("active"):
            return
        self._pulse_t = (self._pulse_t + 0.08 / 2.4) % 1.0
        k = 0.45 * (1 - math.cos(2 * math.pi * self._pulse_t)) / 2
        self.canvas.itemconfigure(self.dot_id, fill=mix(self.status["color"], RING, k))
        self._pulse_job = self.root.after(80, self._pulse)

    # ---------- interaction ----------
    def _press(self, e):
        self._press_at = (e.x_root, e.y_root, self.root.winfo_x(), self.root.winfo_y())
        self._dragging = False

    def _motion(self, e):
        if not self._press_at:
            return
        sx, sy, wx, wy = self._press_at
        if not self._dragging and abs(e.x_root - sx) + abs(e.y_root - sy) < DRAG_THRESHOLD:
            return
        self._dragging = True
        self.root.geometry(f"+{wx + e.x_root - sx}+{wy + e.y_root - sy}")

    def _release(self, _e):
        if self._dragging:
            self.prefs.update(x=self.root.winfo_x(), y=self.root.winfo_y())
            save_prefs(self.prefs)
        elif self._press_at:
            self._open_app()
        self._press_at, self._dragging = None, False

    def _menu(self, e):
        try:
            self.menu.tk_popup(e.x_root, e.y_root)
        finally:
            self.menu.grab_release()

    def _hide(self):
        self.prefs["visible"] = False  # explicit user action; bring back from Settings. Jobs keep running.
        save_prefs(self.prefs)
        self._show(False)

    def _snap(self, corner: str):
        self.prefs.update(corner=corner, x=None, y=None)
        save_prefs(self.prefs)
        self._place()

    def _open_app(self):
        launcher = ROOT / "scripts" / "clipper.ps1"
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
                          "-File", str(launcher), "start"], creationflags=flags)

    # ---------- placement and visibility ----------
    def _place(self):
        self.root.update_idletasks()
        p = self.prefs
        if p.get("x") is not None and p.get("y") is not None:
            x, y = int(p["x"]), int(p["y"])
        else:
            sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
            cw, ch = self.canvas.winfo_reqwidth(), self.canvas.winfo_reqheight()
            m = 12
            corner = p.get("corner", "top-left")
            x = m if "left" in corner else sw - cw - m
            y = m if "top" in corner else sh - ch - 56  # keep clear of the taskbar
        x = max(-40, min(x, self.root.winfo_screenwidth() - 40))
        y = max(0, min(y, self.root.winfo_screenheight() - 40))
        self.root.geometry(f"+{x}+{y}")

    def _show(self, on: bool):
        if on and not self.shown:
            self.root.deiconify()
            self.root.attributes("-topmost", True)
            try:
                no_focus_tool_window(self.root)
            except Exception:
                log.exception("could not set window styles")
        elif not on and self.shown:
            self.root.withdraw()
        changed = on != self.shown
        self.shown = on
        if changed:
            self._restart_pulse()
        if on:
            self._start_animation()
        else:
            self._stop_animation()

    def tick(self):
        disk = load_prefs()
        moved = (disk.get("x"), disk.get("y"), disk.get("corner")) != (
            self.prefs.get("x"), self.prefs.get("y"), self.prefs.get("corner"))
        if not self._dragging:
            self.prefs = disk  # Settings page changes apply here
        st = fetch_status()
        if st is None:
            if time.time() - self.last_seen_backend > 120:
                log.info("backend gone for 2 minutes: exiting")
                self.root.destroy()
                return
            self._show(False)
        else:
            self.last_seen_backend = time.time()
            changed = (st.get("state"), st.get("color"), st.get("active")) != (
                (self.status or {}).get("state"), (self.status or {}).get("color"), (self.status or {}).get("active"))
            self.status = st
            want = bool(self.prefs.get("visible")) and (
                self.prefs.get("show_when") == "always" or st.get("busy") or st.get("state") in ("done", "error"))
            if changed or moved or not self.shown:
                self.draw()
                if not self._dragging:
                    self._place()
            self._show(want)
        self.root.after(1500 if (st and st.get("busy")) or self.shown else 4000, self.tick)

    def run(self):
        self.root.mainloop()


def main():
    DATA.joinpath("logs").mkdir(parents=True, exist_ok=True)
    h = RotatingFileHandler(DATA / "logs" / "companion.log", maxBytes=500_000, backupCount=2, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[h])
    from app.core.instance import AlreadyRunning, InstanceLock
    lock = InstanceLock(DATA / "companion.lock")
    try:
        lock.acquire()
    except AlreadyRunning:
        log.info("companion already running")
        return
    log.info("companion started (pid %s)", os.getpid())
    try:
        Companion().run()
    finally:
        lock.release()
        log.info("companion stopped")


if __name__ == "__main__":
    main()
