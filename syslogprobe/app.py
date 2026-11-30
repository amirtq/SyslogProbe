"""Desktop window for the syslog probe."""

import asyncio
import queue
import sys
import threading
import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import ttk

# `python ./syslogprobe/app.py` puts this directory on the path, not the repo root.
if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from syslogprobe.export import write_csv
from syslogprobe.model import SyslogMessage, matches
from syslogprobe.server import SyslogServer

MAX_MESSAGES = 10_000
WINDOW_WIDTH = 920
WINDOW_HEIGHT = 560

BG = "#1a1b26"
PANEL = "#24283b"
FG = "#c0caf5"
MUTED = "#7c85ab"
PRIMARY = "#7aa2f7"
SUCCESS = "#9ece6a"
ERROR = "#f7768e"
WARNING = "#e0af68"
SELECT = "#33467c"

PROTOCOL_LABELS = {"both": "TCP+UDP", "tcp": "TCP", "udp": "UDP"}
PROTOCOL_BY_LABEL = {label: name for name, label in PROTOCOL_LABELS.items()}
TRANSPORT_LABELS = {"both": "udp+tcp", "tcp": "tcp", "udp": "udp"}

_SEVERITY_TAG = {
    "emerg": "bad",
    "alert": "bad",
    "crit": "bad",
    "err": "bad",
    "warning": "warn",
    "debug": "dim",
}


class SyslogProbeApp:
    """A small window that opens in front, centered on the screen."""

    def __init__(
        self,
        host: str = "0.0.0.0",
        port: int = 514,
        protocols: str = "both",
        export_dir: Path | None = None,
        autostart: bool = True,
    ) -> None:
        self.host = host
        self.port = port
        self._protocols = protocols if protocols in PROTOCOL_LABELS else "both"
        self.export_dir = Path(export_dir) if export_dir is not None else Path.cwd()
        self.autostart = autostart
        self.messages: list[SyslogMessage] = []
        self._by_id: dict[str, SyslogMessage] = {}
        self._seq = 0
        self._query = ""
        self._notice = ""
        self._busy = False
        self._pending_reload = False
        self._closed = False
        self._queue: queue.Queue[SyslogMessage] = queue.Queue()
        self._ui: queue.Queue[Callable[[], None]] = queue.Queue()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._server = SyslogServer(host, port, self._on_syslog, protocols=self._protocols)
        self.root: tk.Tk | None = None
        self._icon_image: tk.PhotoImage | None = None

    def run(self) -> None:
        self.open()
        assert self.root is not None
        self.root.mainloop()

    def open(self) -> None:
        """Build the window and start the listener without entering the event loop."""

        if self.root is not None:
            return
        root = tk.Tk()
        self.root = root
        root.title("SyslogProbe")
        root.configure(bg=BG)
        root.minsize(680, 380)
        self._apply_icon(root)
        self._build(root)
        self._place_window()
        root.protocol("WM_DELETE_WINDOW", self.close)
        self._start_asyncio()
        root.after(30, self._drain)
        root.after(50, self._present)
        if self.autostart:
            self._begin_start()
        else:
            self._show_stopped()

    def _apply_icon(self, root: tk.Tk) -> None:
        logo = Path(__file__).resolve().parent / "assets" / "logo.png"
        if not logo.is_file():
            return
        image = tk.PhotoImage(file=str(logo))
        root.iconphoto(True, image)
        self._icon_image = image

    def close(self) -> None:
        if self.root is None or self._closed:
            return
        self._closed = True
        loop = self._loop
        if loop is not None and loop.is_running():
            future = asyncio.run_coroutine_threadsafe(self._server.stop(), loop)
            try:
                future.result(timeout=2)
            except Exception:
                pass
            loop.call_soon_threadsafe(loop.stop)
        if self._thread is not None:
            self._thread.join(timeout=2)
        root = self.root
        self.root = None
        root.destroy()

    def _build(self, root: tk.Tk) -> None:
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("Treeview", background=BG, fieldbackground=BG, foreground=FG, borderwidth=0, rowheight=24, font=("Menlo", 12))
        style.configure("Treeview.Heading", background=PANEL, foreground=MUTED, borderwidth=0, relief="flat", font=("TkDefaultFont", 11, "bold"))
        style.map("Treeview", background=[("selected", SELECT)], foreground=[("selected", FG)])
        style.configure("Vertical.TScrollbar", background=PANEL, troughcolor=BG, borderwidth=0, arrowsize=12)
        style.configure(
            "TCombobox",
            fieldbackground=BG,
            background=PANEL,
            foreground=FG,
            borderwidth=0,
            arrowsize=14,
            padding=4,
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", BG)],
            foreground=[("readonly", FG)],
            selectbackground=[("readonly", SELECT)],
            selectforeground=[("readonly", FG)],
        )
        for name, color in (
            ("Stop.TButton", ERROR),
            ("Start.TButton", SUCCESS),
            ("Export.TButton", PRIMARY),
            ("Clear.TButton", WARNING),
        ):
            style.configure(name, background=color, foreground="#1a1b26", borderwidth=0, padding=(12, 5), font=("TkDefaultFont", 12, "bold"))
            style.map(name, background=[("active", color), ("disabled", PANEL)])

        header = tk.Frame(root, bg=PANEL, padx=12, pady=10)
        header.pack(fill="x")
        header.columnconfigure(1, weight=1)

        tk.Label(header, text="SyslogProbe", bg=PANEL, fg=PRIMARY, font=("TkDefaultFont", 14, "bold")).grid(row=0, column=0, sticky="w")
        self.status = tk.Label(header, text="starting", bg=PANEL, fg=MUTED, font=("TkDefaultFont", 12), anchor="w")
        self.status.grid(row=0, column=1, sticky="ew", padx=12)
        self.toggle_button = ttk.Button(header, text="Stop", style="Stop.TButton", command=self._toggle)
        self.toggle_button.grid(row=0, column=2, sticky="e")

        settings = tk.Frame(header, bg=PANEL)
        settings.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        tk.Label(settings, text="Port", bg=PANEL, fg=MUTED, font=("TkDefaultFont", 12)).pack(side="left")
        self.port_var = tk.StringVar(value=str(self.port))
        self.port_entry = tk.Entry(
            settings,
            textvariable=self.port_var,
            width=7,
            bg=BG,
            fg=FG,
            insertbackground=FG,
            relief="flat",
            highlightthickness=1,
            highlightbackground="#3b4261",
            highlightcolor=PRIMARY,
            font=("TkDefaultFont", 12),
        )
        self.port_entry.pack(side="left", padx=(8, 16))
        self.port_entry.bind("<Return>", self._commit_port)
        self.port_entry.bind("<FocusOut>", self._commit_port)
        tk.Label(settings, text="Listen", bg=PANEL, fg=MUTED, font=("TkDefaultFont", 12)).pack(side="left")
        self.protocol_var = tk.StringVar(value=PROTOCOL_LABELS[self._protocols])
        self.protocol_box = ttk.Combobox(
            settings,
            textvariable=self.protocol_var,
            values=tuple(PROTOCOL_LABELS.values()),
            state="readonly",
            width=10,
            font=("TkDefaultFont", 12),
        )
        self.protocol_box.pack(side="left", padx=(8, 0))
        self.protocol_box.bind("<<ComboboxSelected>>", self._commit_protocol)

        self._hint = "Filter host, priority, message"
        self.filter_var = tk.StringVar(value=self._hint)
        self.filter_entry = tk.Entry(
            header,
            textvariable=self.filter_var,
            bg=BG,
            fg=FG,
            insertbackground=FG,
            relief="flat",
            highlightthickness=1,
            highlightbackground="#3b4261",
            highlightcolor=PRIMARY,
            font=("TkDefaultFont", 12),
        )
        self.filter_entry.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        self.filter_entry.configure(fg=MUTED)
        self.filter_entry.bind("<FocusIn>", self._clear_filter_hint)
        self.filter_entry.bind("<FocusOut>", self._restore_filter_hint)
        actions = tk.Frame(header, bg=PANEL)
        actions.grid(row=2, column=2, sticky="e", padx=(8, 0), pady=(10, 0))
        self.clear_button = ttk.Button(actions, text="Clear logs", style="Clear.TButton", command=self._clear_logs)
        self.clear_button.pack(side="left")
        ttk.Button(actions, text="Export CSV", style="Export.TButton", command=self._export).pack(side="left", padx=(8, 0))

        body = tk.Frame(root, bg=BG)
        body.pack(fill="both", expand=True, padx=8, pady=8)
        columns = ("time", "priority", "host", "message")
        self.tree = ttk.Treeview(body, columns=columns, show="headings", selectmode="browse")
        self.tree.heading("time", text="Time")
        self.tree.heading("priority", text="Priority")
        self.tree.heading("host", text="Host")
        self.tree.heading("message", text="Message")
        self.tree.column("time", width=90, minwidth=70, stretch=False, anchor="w")
        self.tree.column("priority", width=140, minwidth=100, stretch=False, anchor="w")
        self.tree.column("host", width=160, minwidth=80, stretch=False, anchor="w")
        self.tree.column("message", width=400, minwidth=120, stretch=True, anchor="w")
        self.tree.tag_configure("bad", foreground=ERROR)
        self.tree.tag_configure("warn", foreground=WARNING)
        self.tree.tag_configure("dim", foreground=MUTED)
        scroll = ttk.Scrollbar(body, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.bind("<s>", self._on_key_toggle)
        self.tree.bind("<e>", self._on_key_export)
        self.tree.bind("<c>", self._on_key_clear)
        self.tree.bind("<slash>", self._focus_filter)
        self.tree.bind("<Key-/>", self._focus_filter)

        self.detail = tk.Text(
            root,
            height=1,
            wrap="none",
            bg=PANEL,
            fg=FG,
            bd=0,
            highlightthickness=0,
            font=("Menlo", 12),
            padx=12,
            pady=6,
        )
        self.detail.pack(fill="x")
        self.detail.configure(state="disabled")

        self.summary = tk.Label(root, text="", bg=PANEL, fg=MUTED, anchor="w", font=("TkDefaultFont", 11), padx=12, pady=6)
        self.summary.pack(fill="x")

        root.bind("<Escape>", self._clear_filter)
        self.filter_var.trace_add("write", self._on_filter)
        self.tree.focus_set()
        self._show_detail(None)
        self._refresh_summary()

    def _place_window(self) -> None:
        assert self.root is not None
        self.root.update_idletasks()
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        width = min(WINDOW_WIDTH, max(680, screen_w - 80))
        height = min(WINDOW_HEIGHT, max(380, screen_h - 120))
        x = max(0, (screen_w - width) // 2)
        y = max(0, (screen_h - height) // 2)
        self.root.geometry(f"{width}x{height}+{x}+{y}")

    def _present(self) -> None:
        if self.root is None or self._closed:
            return
        self.root.lift()
        self.root.focus_force()
        # macOS ignores a plain raise from a terminal. A short topmost flag
        # brings the window forward, then it behaves like any other window.
        self.root.attributes("-topmost", True)
        self.root.after(200, self._drop_topmost)

    def _drop_topmost(self) -> None:
        if self.root is None or self._closed:
            return
        self.root.attributes("-topmost", False)

    def _start_asyncio(self) -> None:
        ready = threading.Event()
        self._loop = asyncio.new_event_loop()

        def runner() -> None:
            assert self._loop is not None
            asyncio.set_event_loop(self._loop)
            self._loop.call_soon(ready.set)
            self._loop.run_forever()
            pending = asyncio.all_tasks(self._loop)
            for task in pending:
                task.cancel()
            if pending:
                self._loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            self._loop.close()

        self._thread = threading.Thread(target=runner, name="syslogprobe", daemon=True)
        self._thread.start()
        ready.wait(timeout=2)

    def _on_syslog(self, message: SyslogMessage) -> None:
        self._queue.put(message)

    def _drain(self) -> None:
        if self._closed or self.root is None:
            return
        while True:
            try:
                message = self._queue.get_nowait()
            except queue.Empty:
                break
            self._notice = ""
            self._add_message(message)
        while True:
            try:
                callback = self._ui.get_nowait()
            except queue.Empty:
                break
            callback()
        if self.root is not None and not self._closed:
            self.root.after(40, self._drain)

    def _later(self, callback: Callable[[], None]) -> None:
        self._ui.put(callback)

    def _toggle(self) -> None:
        if self._busy or self._loop is None:
            return
        self._busy = True
        if self._server.running:
            future = asyncio.run_coroutine_threadsafe(self._server.stop(), self._loop)
            future.add_done_callback(lambda _future: self._later(self._finish_stop))
            return
        self._begin_start()

    def _begin_start(self) -> None:
        if self._loop is None:
            return
        self._busy = True
        future = asyncio.run_coroutine_threadsafe(self._server.start(), self._loop)

        def done(finished: asyncio.Future[None]) -> None:
            error = finished.exception()
            if error is None:
                self._later(self._finish_start)
            else:
                self._later(lambda: self._finish_bind_error(error))

        future.add_done_callback(done)

    def _finish_start(self) -> None:
        self._busy = False
        self._show_running()
        self._continue_pending()

    def _finish_stop(self) -> None:
        self._busy = False
        self._show_stopped()
        self._continue_pending()

    def _finish_bind_error(self, error: BaseException) -> None:
        self._busy = False
        reason = getattr(error, "strerror", None) or str(error)
        self._show_stopped(f"could not bind {self.host}:{self.port}")
        self._notice = reason
        self._refresh_summary()

    def _show_running(self) -> None:
        self.toggle_button.configure(text="Stop", style="Stop.TButton")
        mode = TRANSPORT_LABELS[self._protocols]
        self.status.configure(text=f"●  {self.host}:{self.port}  {mode}", fg=SUCCESS)
        self._refresh_summary()
        if not self.messages:
            self._show_detail(None)

    def _show_stopped(self, text: str = "stopped") -> None:
        self.toggle_button.configure(text="Start", style="Start.TButton")
        self.status.configure(text=f"○  {text}", fg=WARNING)
        self._refresh_summary()
        if not self.tree.get_children():
            self._show_detail(None)

    def _on_filter(self, *_args) -> None:
        value = self.filter_var.get()
        if value == self._hint:
            value = ""
        self._query = value.strip()
        self._rebuild()

    def _add_message(self, message: SyslogMessage) -> None:
        self._seq += 1
        message.id = str(self._seq)
        self.messages.append(message)
        self._by_id[message.id] = message
        dropped: SyslogMessage | None = None
        if len(self.messages) > MAX_MESSAGES:
            dropped = self.messages.pop(0)
            self._by_id.pop(dropped.id, None)
        children = self.tree.get_children()
        selected = self.tree.selection()
        follow = not selected or (bool(children) and selected[0] == children[-1])
        if dropped is not None and self.tree.exists(dropped.id):
            self.tree.delete(dropped.id)
        if matches(message, self._query):
            self._insert(message)
            if follow:
                self.tree.selection_set(message.id)
                self.tree.see(message.id)
                self._show_detail(message)
        self._refresh_summary()

    def _rebuild(self) -> None:
        children = self.tree.get_children()
        if children:
            self.tree.delete(*children)
        last: SyslogMessage | None = None
        for message in self.messages:
            if not matches(message, self._query):
                continue
            self._insert(message)
            last = message
        if last is not None:
            self.tree.selection_set(last.id)
            self.tree.see(last.id)
        self._show_detail(last)
        self._refresh_summary()

    def _insert(self, message: SyslogMessage) -> None:
        tag = _SEVERITY_TAG.get(message.severity, "")
        self.tree.insert(
            "",
            "end",
            iid=message.id,
            values=(
                message.received_at.strftime("%H:%M:%S"),
                message.priority_name,
                message.display_host,
                message.message.replace("\n", " "),
            ),
            tags=(tag,) if tag else (),
        )

    def _on_select(self, _event=None) -> None:
        selected = self.tree.selection()
        if not selected:
            self._show_detail(None)
            return
        self._show_detail(self._by_id.get(selected[0]))

    def _show_detail(self, message: SyslogMessage | None) -> None:
        if message is None:
            if self._query and self.messages:
                text = "No messages match this filter"
            elif self._server.running:
                mode = TRANSPORT_LABELS[self._protocols]
                text = f"Waiting for syslog on {self.host}:{self.port} {mode}"
            else:
                text = "Server is stopped"
        else:
            parts = [message.priority_name, message.display_host]
            if message.app not in ("", "-"):
                app = message.app if message.procid in ("", "-") else f"{message.app}[{message.procid}]"
                parts.append(app)
            parts.append(message.message.replace("\n", " "))
            text = "  ".join(parts)
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("1.0", text)
        self.detail.configure(state="disabled")

    def _refresh_summary(self) -> None:
        total = len(self.messages)
        shown = len(self.tree.get_children())
        count = f"{shown} of {total}" if self._query else f"{total} received"
        state = "listening" if self._server.running else "stopped"
        text = f"{count} · {state}"
        if self._notice:
            text = f"{text}    {self._notice}"
        self.summary.configure(text=text)

    def _export(self) -> None:
        visible = [message for message in self.messages if matches(message, self._query)]
        if not visible:
            self._notice = "Nothing to export"
            self._refresh_summary()
            return
        try:
            path = write_csv(visible, self.export_dir)
        except OSError as exc:
            self._notice = f"Export failed: {exc}"
            self._refresh_summary()
            return
        self._notice = f"Wrote {len(visible)} rows to {path.name}"
        self._refresh_summary()

    def _clear_logs(self) -> None:
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
        self.messages.clear()
        self._by_id.clear()
        children = self.tree.get_children()
        if children:
            self.tree.delete(*children)
        self._notice = "Cleared logs"
        self._show_detail(None)
        self._refresh_summary()

    def _clear_filter_hint(self, _event=None) -> None:
        if self.filter_var.get() == self._hint:
            self.filter_var.set("")
            self.filter_entry.configure(fg=FG)

    def _restore_filter_hint(self, _event=None) -> None:
        if not self.filter_var.get().strip():
            self.filter_entry.configure(fg=MUTED)
            self.filter_var.set(self._hint)

    def _clear_filter(self, _event=None) -> str:
        self.filter_var.set("")
        self.filter_entry.configure(fg=FG)
        self.tree.focus_set()
        return "break"

    def _focus_filter(self, _event=None) -> str:
        self._clear_filter_hint()
        self.filter_entry.focus_set()
        return "break"

    def _on_key_toggle(self, _event=None) -> str:
        self._toggle()
        return "break"

    def _on_key_export(self, _event=None) -> str:
        self._export()
        return "break"

    def _on_key_clear(self, _event=None) -> str:
        self._clear_logs()
        return "break"

    def _commit_port(self, _event=None) -> str:
        self._apply_listener()
        return "break"

    def _commit_protocol(self, _event=None) -> None:
        self._apply_listener()

    def _desired_settings(self) -> tuple[int, str] | None:
        try:
            port = int(self.port_var.get().strip())
        except ValueError:
            port = 0
        protocols = PROTOCOL_BY_LABEL.get(self.protocol_var.get())
        if protocols is None:
            protocols = self._protocols
            self.protocol_var.set(PROTOCOL_LABELS[protocols])
        if not 1 <= port <= 65535:
            self.port_var.set(str(self.port))
            self._notice = "Port must be from 1 to 65535"
            self._refresh_summary()
            return None
        self.port_var.set(str(port))
        if self._notice == "Port must be from 1 to 65535":
            self._notice = ""
            self._refresh_summary()
        return port, protocols

    def _apply_listener(self) -> None:
        """Restart the listener when the port or protocol changed while it is running."""

        if self._closed:
            return
        desired = self._desired_settings()
        if desired is None:
            return
        port, protocols = desired
        if self._busy or self._loop is None:
            self._pending_reload = True
            return
        self._pending_reload = False
        same = port == self._server.port and protocols == self._server.protocols
        if not self._server.running:
            self._server.port = port
            self._server.protocols = protocols
            self.port = port
            self._protocols = protocols
            return
        if same:
            return
        self._busy = True
        future = asyncio.run_coroutine_threadsafe(self._server.restart(port, protocols), self._loop)

        def done(finished: asyncio.Future[None]) -> None:
            error = finished.exception()
            if error is None:
                self._later(lambda port=port, protocols=protocols: self._finish_reload(port, protocols))
            else:
                self._later(lambda port=port, protocols=protocols, error=error: self._finish_reload_error(error, port, protocols))

        future.add_done_callback(done)

    def _finish_reload(self, port: int, protocols: str) -> None:
        self.port = port
        self._protocols = protocols
        self._busy = False
        self._notice = ""
        self._show_running()
        self._continue_pending()

    def _finish_reload_error(self, error: BaseException, port: int, protocols: str) -> None:
        self.port = port
        self._protocols = protocols
        self._busy = False
        reason = getattr(error, "strerror", None) or str(error)
        self._show_stopped(f"could not bind {self.host}:{port}")
        self._notice = reason
        self._refresh_summary()
        self._continue_pending()

    def _continue_pending(self) -> None:
        if self._pending_reload and not self._busy:
            self._apply_listener()


if __name__ == "__main__":
    from syslogprobe.__main__ import main

    main()
