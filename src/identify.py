import queue
import struct
import threading
import zipfile
from collections.abc import Callable
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, scrolledtext, ttk

import tree_sitter_java as tsjava
from tree_sitter import Language, Parser, Query, QueryCursor

JAVA_LANGUAGE = Language(tsjava.language())
PARSER = Parser(JAVA_LANGUAGE)
CLASS_QUERY = Query(
    JAVA_LANGUAGE,
    """
    (class_declaration
      name: (identifier) @class_name
      (superclass (type_identifier) @superclass_name)?)
    """,
)


def extract_archive(archive_path: Path, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    output_root = output_dir.resolve()

    with zipfile.ZipFile(archive_path) as archive:
        for member in archive.infolist():
            destination = (output_root / member.filename).resolve()
            if not destination.is_relative_to(output_root):
                raise ValueError(f"Archive contains an unsafe path: {member.filename}")

            if member.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
                continue

            destination.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(member) as source, destination.open("wb") as target:
                target.write(source.read())


def read_all_files(
    root_dir: Path, emit: Callable[[str], None]
) -> dict[Path, bytes]:
    if root_dir.is_file():
        paths = [root_dir] if root_dir.suffix.lower() in {".java", ".class"} else []
    else:
        paths = sorted(
            path
            for path in root_dir.rglob("*")
            if path.is_file() and path.suffix.lower() in {".java", ".class"}
        )

    file_contents = {}
    for path in paths:
        try:
            file_contents[path] = path.read_bytes()
        except OSError as error:
            emit(f"Skipping {path}: {error}")

    return file_contents


def identify_compiled_class(code: bytes) -> tuple[str, str | None]:
    if len(code) < 10 or code[:4] != b"\xca\xfe\xba\xbe":
        raise ValueError("not a valid Java class file")

    constant_pool_count = struct.unpack_from(">H", code, 8)[0]
    constant_pool: list[tuple[int, int | bytes] | None] = [None] * constant_pool_count
    offset = 10
    index = 1

    while index < constant_pool_count:
        if offset >= len(code):
            raise ValueError("truncated constant pool")
        tag = code[offset]
        offset += 1

        if tag == 1:
            if offset + 2 > len(code):
                raise ValueError("truncated constant pool UTF-8 entry")
            length = struct.unpack_from(">H", code, offset)[0]
            offset += 2
            end = offset + length
            if end > len(code):
                raise ValueError("truncated constant pool UTF-8 data")
            constant_pool[index] = (tag, code[offset:end])
            offset = end
        elif tag in {3, 4, 9, 10, 11, 12, 17, 18}:
            size = 4 if tag in {3, 4} else 4
            if offset + size > len(code):
                raise ValueError("truncated constant pool entry")
            constant_pool[index] = (tag, 0)
            offset += size
        elif tag in {5, 6}:
            if offset + 8 > len(code):
                raise ValueError("truncated constant pool entry")
            constant_pool[index] = (tag, 0)
            offset += 8
            index += 1
        elif tag in {7, 8, 16, 19, 20}:
            if offset + 2 > len(code):
                raise ValueError("truncated constant pool entry")
            value = struct.unpack_from(">H", code, offset)[0]
            constant_pool[index] = (tag, value)
            offset += 2
        elif tag == 15:
            if offset + 3 > len(code):
                raise ValueError("truncated constant pool entry")
            constant_pool[index] = (tag, 0)
            offset += 3
        else:
            raise ValueError(f"unknown constant pool tag: {tag}")
        index += 1

    if offset + 6 > len(code):
        raise ValueError("truncated class definition")
    _, this_class, super_class = struct.unpack_from(">HHH", code, offset)

    def class_name(class_index: int) -> str:
        if not 0 < class_index < constant_pool_count:
            raise ValueError("invalid class reference")
        class_entry = constant_pool[class_index]
        if class_entry is None or class_entry[0] != 7:
            raise ValueError("invalid class entry in constant pool")

        name_index = class_entry[1]
        if not isinstance(name_index, int) or not 0 < name_index < constant_pool_count:
            raise ValueError("invalid class name reference")
        name_entry = constant_pool[name_index]
        if name_entry is None or name_entry[0] != 1 or not isinstance(name_entry[1], bytes):
            raise ValueError("invalid UTF-8 class name entry")
        return name_entry[1].decode("utf-8", errors="replace").replace("/", ".")

    return class_name(this_class), class_name(super_class) if super_class else None


def identify_classes(
    file_contents: dict[Path, bytes], emit: Callable[[str], None]
) -> None:
    for file_path, code in file_contents.items():
        if file_path.suffix.lower() == ".class":
            try:
                class_name, superclass = identify_compiled_class(code)
            except ValueError as error:
                emit(f"Skipping {file_path}: {error}")
                continue
            parent = superclass if superclass else "no superclass"
            emit(f"{file_path}: {class_name} extends {parent} [compiled]")
            continue

        tree = PARSER.parse(code)
        matches = QueryCursor(CLASS_QUERY).matches(tree.root_node)

        for _, captures in matches:
            class_name = captures["class_name"][0].text.decode("utf-8")
            superclass_nodes = captures.get("superclass_name", [])
            superclass = (
                superclass_nodes[0].text.decode("utf-8")
                if superclass_nodes
                else "Object (implicit)"
            )
            emit(f"{file_path}: {class_name} extends {superclass}")


def run_job(
    input_path: Path, output_dir: Path | None, emit: Callable[[str], None]
) -> None:
    if not input_path.exists():
        raise FileNotFoundError(f"Input path does not exist: {input_path}")

    root_dir = input_path
    if input_path.is_file() and input_path.suffix.lower() == ".jar":
        if output_dir is None:
            output_dir = input_path.with_name(f"{input_path.stem}_extracted")
        emit(f"Extracting {input_path} to {output_dir}")
        extract_archive(input_path, output_dir)
        root_dir = output_dir
    elif input_path.is_file() and input_path.suffix.lower() not in {".java", ".class"}:
        raise ValueError("Choose a Java source file, compiled class, folder, or JAR archive.")

    emit(f"Reading Java source and compiled class files from {root_dir}")
    file_contents = read_all_files(root_dir, emit)
    if not file_contents:
        emit(f"No Java source or compiled class files found in {root_dir}")
        return

    emit(f"Found {len(file_contents)} Java file(s).")
    identify_classes(file_contents, emit)
    emit("Analysis complete.")


class IdentifyApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.messages: queue.Queue[tuple[str, str]] = queue.Queue()

        root.title("Catalyst - Java Identifier")
        root.geometry("850x650")
        root.minsize(600, 450)

        container = ttk.Frame(root, padding=16)
        container.pack(fill=tk.BOTH, expand=True)

        ttk.Label(
            container, text="Catalyst Java Identifier", font=("TkDefaultFont", 18, "bold")
        ).pack(anchor=tk.W, pady=(0, 12))

        self.form = ttk.Frame(container)
        self.form.pack(fill=tk.X, pady=(0, 12))
        self.form.columnconfigure(1, weight=1)

        ttk.Label(self.form, text="Java/.class file, folder, or JAR:").grid(
            row=0, column=0, sticky=tk.W, padx=(0, 8), pady=4
        )
        self.input_entry = ttk.Entry(self.form)
        self.input_entry.grid(row=0, column=1, sticky=tk.EW, pady=4)
        ttk.Button(self.form, text="Browse file...", command=self.browse_file).grid(
            row=0, column=2, padx=(8, 0), pady=4
        )
        ttk.Button(self.form, text="Browse folder...", command=self.browse_folder).grid(
            row=0, column=3, padx=(8, 0), pady=4
        )

        ttk.Label(self.form, text="JAR extraction folder (optional):").grid(
            row=1, column=0, sticky=tk.W, padx=(0, 8), pady=4
        )
        self.output_entry = ttk.Entry(self.form)
        self.output_entry.grid(row=1, column=1, sticky=tk.EW, pady=4)
        ttk.Button(self.form, text="Browse...", command=self.browse_output).grid(
            row=1, column=2, columnspan=2, sticky=tk.EW, padx=(8, 0), pady=4
        )

        self.run_button = ttk.Button(self.form, text="Start analysis", command=self.start)
        self.run_button.grid(row=2, column=1, sticky=tk.W, pady=(8, 0))

        ttk.Label(container, text="Terminal").pack(anchor=tk.W)
        self.terminal = scrolledtext.ScrolledText(
            container,
            height=16,
            state=tk.DISABLED,
            wrap=tk.WORD,
            font=("Menlo", 11),
            background="#151515",
            foreground="#e6e6e6",
            insertbackground="#e6e6e6",
        )
        self.terminal.pack(fill=tk.BOTH, expand=True, pady=(4, 0))
        self.root.after(100, self.poll_messages)

    def browse_file(self) -> None:
        selected = filedialog.askopenfilename(
            title="Choose Java source, compiled class, or JAR",
            filetypes=[
                ("Java source, class, and JAR", "*.java *.class *.jar"),
                ("All files", "*"),
            ],
        )
        if selected:
            self.input_entry.delete(0, tk.END)
            self.input_entry.insert(0, selected)

    def browse_folder(self) -> None:
        selected = filedialog.askdirectory(
            title="Choose folder containing Java source or compiled class files"
        )
        if selected:
            self.input_entry.delete(0, tk.END)
            self.input_entry.insert(0, selected)

    def browse_output(self) -> None:
        selected = filedialog.askdirectory(title="Choose JAR extraction folder")
        if selected:
            self.output_entry.delete(0, tk.END)
            self.output_entry.insert(0, selected)

    def append_terminal(self, message: str) -> None:
        self.terminal.configure(state=tk.NORMAL)
        self.terminal.insert(tk.END, message + "\n")
        self.terminal.see(tk.END)
        self.terminal.configure(state=tk.DISABLED)

    def start(self) -> None:
        input_value = self.input_entry.get().strip()
        if not input_value:
            self.append_terminal("Choose a Java/.class file, folder, or JAR to begin.")
            return

        input_path = Path(input_value).expanduser()
        output_value = self.output_entry.get().strip()
        output_dir = Path(output_value).expanduser() if output_value else None
        self.run_button.configure(state=tk.DISABLED)
        self.append_terminal(f"Starting analysis for {input_path}")

        threading.Thread(
            target=self.run_in_background,
            args=(input_path, output_dir),
            daemon=True,
        ).start()

    def run_in_background(self, input_path: Path, output_dir: Path | None) -> None:
        try:
            run_job(
                input_path,
                output_dir,
                lambda message: self.messages.put(("log", message)),
            )
        except (OSError, ValueError, zipfile.BadZipFile) as error:
            self.messages.put(("log", f"Error: {error}"))
            self.messages.put(("done", "error"))
        else:
            self.messages.put(("done", "success"))

    def poll_messages(self) -> None:
        try:
            while True:
                kind, message = self.messages.get_nowait()
                if kind == "log":
                    self.append_terminal(message)
                else:
                    self.run_button.configure(state=tk.NORMAL)
                    if message == "success":
                        self.form.pack_forget()
        except queue.Empty:
            pass

        self.root.after(100, self.poll_messages)


def main() -> None:
    root = tk.Tk()
    IdentifyApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
