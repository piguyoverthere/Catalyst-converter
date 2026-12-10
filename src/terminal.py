import queue
import tkinter as tk
from collections.abc import Callable
from tkinter import scrolledtext, ttk


class Terminal(ttk.Frame):
    def __init__(
        self,
        master: tk.Misc,
        on_done: Callable[[str], None] | None = None,
        poll_interval: int = 100,
    ) -> None:
        super().__init__(master)
        self.on_done = on_done
        self.poll_interval = poll_interval
        self.messages: queue.Queue[tuple[str, str]] = queue.Queue()

        ttk.Label(self, text="Terminal").pack(anchor=tk.W)
        self.terminal = scrolledtext.ScrolledText(
            self,
            height=16,
            state=tk.DISABLED,
            wrap=tk.WORD,
            font=("Menlo", 11),
            background="#151515",
            foreground="#e6e6e6",
            insertbackground="#e6e6e6",
        )
        self.terminal.pack(fill=tk.BOTH, expand=True, pady=(4, 0))

        self.pack(fill=tk.BOTH, expand=True)
        self.after(poll_interval, self.poll_messages)

    @property
    def text(self) -> scrolledtext.ScrolledText:
        return self.terminal

    def append(self, message: str) -> None:
        self.terminal.configure(state=tk.NORMAL)
        self.terminal.insert(tk.END, message + "\n")
        self.terminal.see(tk.END)
        self.terminal.configure(state=tk.DISABLED)

    def append_terminal(self, message: str) -> None:
        self.append(message)

    def emit(self, message: str) -> None:
        self.messages.put(("log", message))

    def finish(self, status: str) -> None:
        self.messages.put(("done", status))

    def poll_messages(self) -> None:
        try:
            while True:
                kind, message = self.messages.get_nowait()
                if kind == "log":
                    self.append(message)
                elif self.on_done is not None:
                    self.on_done(message)
        except queue.Empty:
            pass

        self.after(self.poll_interval, self.poll_messages)
