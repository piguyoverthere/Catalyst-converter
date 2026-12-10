import argparse
import json
import os
import struct
import sys
import threading
import tkinter as tk
import zipfile
from collections.abc import Callable
from pathlib import Path
from tkinter import filedialog, ttk

try:
    from .terminal import Terminal
except ImportError:
    from terminal import Terminal

from tree_sitter import Query, QueryCursor

from constructors.block import Block
from java_parser import JAVA_LANGUAGE, extends_block, parse_java, walk_nodes

CLASS_QUERY = Query(
    JAVA_LANGUAGE,
    """
    (class_declaration
      name: (identifier) @class_name
      (superclass (type_identifier) @superclass_name)?)
    """,
)

def convert_block(block: Path, emit: Callable[[str], None] = print) -> Block:
    block_path = Path(block).expanduser().resolve()
    if not block_path.is_file() or block_path.suffix.lower() not in {".java", ".class"}:
        raise ValueError(f"Choose a Java source or compiled class file: {block_path}")

    assets_roots = _resource_assets_roots(block_path)
    if not assets_roots:
        raise FileNotFoundError(
            f"No Java resource assets directory found above {block_path}."
        )

    assets_root, blockstate_path = _blockstate_path(block_path, assets_roots)
    model_path = _model_path(blockstate_path, assets_root)
    texture_width, texture_height = _texture_dimensions(model_path, assets_root)
    namespace = blockstate_path.parent.parent.name
    block_name = blockstate_path.stem
    project_root = _project_root_for_assets(assets_root)
    bedrock_geo_path = (
        project_root
        / "build"
        / "bedrock"
        / "geometry"
        / namespace
        / f"{block_name}.geo.json"
    )

    return Block.createFromJava(
        model_path,
        texture_width / 16,
        texture_height / 16,
        geometry_identifier=f"geometry.{namespace}.{block_name}",
        texture_width=texture_width,
        texture_height=texture_height,
        bedrock_geo_path=bedrock_geo_path,
        block_javapath=block_path if block_path.suffix.lower() == ".java" else None,
        emit=emit,
    )


def _snake_case(value: str) -> str:
    result = []
    for index, character in enumerate(value):
        if index and character.isupper():
            result.append("_")
        result.append(character.lower())
    return "".join(result)


def _resource_assets_roots(java_path: Path) -> list[Path]:
    roots = []
    for parent in java_path.parents:
        for resource_dir in (
            parent / "src" / "main" / "resources",
            parent / "src" / "generated" / "resources",
        ):
            assets = resource_dir / "assets"
            if assets.is_dir() and assets not in roots:
                roots.append(assets)
        for assets in (parent / "assets", parent / "resources" / "assets"):
            if assets.is_dir() and assets not in roots:
                roots.append(assets)
    return roots


def _project_root_for_assets(assets_root: Path) -> Path:
    parts = assets_root.parts
    if len(parts) >= 4 and parts[-4:] in {
        ("src", "main", "resources", "assets"),
        ("src", "generated", "resources", "assets"),
    }:
        return assets_root.parents[3]
    if len(parts) >= 2 and parts[-2:] == ("resources", "assets"):
        return assets_root.parents[1]
    return assets_root.parent


def _blockstate_path(java_path: Path, assets_roots: list[Path]) -> tuple[Path, Path]:
    registered_ids = []
    if java_path.suffix.lower() == ".java":
        tree = parse_java(java_path.read_bytes())
        for node in walk_nodes(tree.root_node):
            if node.type != "method_invocation":
                continue
            method_name = node.child_by_field_name("name")
            arguments = node.child_by_field_name("arguments")
            if (
                method_name is None
                or method_name.text.decode("utf-8")
                not in {"register", "registerBlock", "registerSimpleBlock"}
                or arguments is None
                or not arguments.named_children
            ):
                continue
            first_argument = arguments.named_children[0]
            if first_argument.type != "string_literal":
                continue
            registered_id = first_argument.text.decode("utf-8")[1:-1]
            if registered_id and all(
                character.isalnum() or character in "_./-"
                for character in registered_id
            ):
                registered_ids.append(registered_id)
    else:
        class_name, _ = identify_compiled_class(java_path.read_bytes())
        if class_name.rsplit(".", 1)[-1] != java_path.stem:
            raise ValueError(f"{java_path} does not match its compiled class name.")
    fallback_names = [_snake_case(java_path.stem)]
    if java_path.stem.endswith("Block"):
        fallback_names.append(_snake_case(java_path.stem.removesuffix("Block")))
    candidate_names = list(dict.fromkeys([*registered_ids, *fallback_names]))
    matches = [
        (assets_root, path)
        for assets_root in assets_roots
        for namespace in assets_root.iterdir()
        if namespace.is_dir()
        for path in (namespace / "blockstates").glob("*.json")
        if path.stem in candidate_names
    ]

    if not matches:
        raise FileNotFoundError(
            f"No matching blockstate JSON found for {java_path.name} "
            "under the Java project resources."
        )
    if len(matches) > 1:
        paths = ", ".join(str(path) for _, path in matches)
        raise ValueError(f"Multiple blockstate files match {java_path.name}: {paths}")
    return matches[0]


def _model_path(blockstate_path: Path, assets_root: Path) -> Path:
    blockstate = json.loads(blockstate_path.read_text(encoding="utf-8"))
    model_names = set()

    def collect_models(value: object) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                if key == "model" and isinstance(child, str):
                    model_names.add(child)
                else:
                    collect_models(child)
        elif isinstance(value, list):
            for child in value:
                collect_models(child)

    collect_models(blockstate)
    models = set()
    for model_name in model_names:
        if ":" in model_name:
            namespace, model_name = model_name.split(":", 1)
            model_assets = assets_root / namespace
        else:
            model_assets = blockstate_path.parent.parent
        model_path = model_assets / "models" / f"{model_name}.json"
        if model_path.is_file():
            models.add(model_path)

    if not models:
        raise FileNotFoundError(f"No model JSON found for {blockstate_path}")
    if len(models) > 1:
        paths = ", ".join(str(path) for path in sorted(models))
        raise ValueError(f"{blockstate_path} references multiple models: {paths}")
    return models.pop()


def _texture_dimensions(model_path: Path, assets_root: Path) -> tuple[int, int]:
    model = json.loads(model_path.read_text(encoding="utf-8"))
    textures = model.get("textures", {})
    texture_names = set()

    def resolve_texture(name: str, seen: set[str]) -> str | None:
        if name in seen:
            raise ValueError(f"Cyclic texture reference in {model_path}: {name}")
        seen.add(name)
        texture = textures.get(name)
        if not isinstance(texture, str):
            return None
        if texture.startswith("#"):
            return resolve_texture(texture[1:], seen)
        return texture

    for name in textures:
        texture_name = resolve_texture(name, set())
        if texture_name:
            texture_names.add(texture_name)
    if not texture_names:
        raise ValueError(f"No texture paths found in model JSON: {model_path}")

    dimensions = set()
    for texture_name in texture_names:
        if ":" in texture_name:
            namespace, texture_name = texture_name.split(":", 1)
            texture_assets = assets_root / namespace
        else:
            texture_assets = model_path.parents[2]
        texture_path = texture_assets / "textures" / texture_name
        if texture_path.suffix.lower() != ".png":
            texture_path = texture_path.with_suffix(".png")
        try:
            header = texture_path.read_bytes()[:24]
        except OSError as error:
            raise FileNotFoundError(
                f"Could not read texture {texture_path}: {error}"
            ) from error
        if len(header) < 24 or header[:8] != b"\x89PNG\r\n\x1a\n":
            raise ValueError(f"Texture is not a valid PNG image: {texture_path}")
        width, height = struct.unpack_from(">II", header, 16)
        if width == 0 or height == 0:
            raise ValueError(f"Texture has invalid dimensions: {texture_path}")
        dimensions.add((width, height))

    if len(dimensions) > 1:
        raise ValueError(f"Model textures have inconsistent dimensions: {model_path}")
    return dimensions.pop()


def remove_comments(code: str) -> str:
    """Remove Java comments while preserving strings, characters, and text blocks."""
    source = code.encode("utf-8")
    tree = parse_java(source)
    comments = sorted(
        (
            node
            for node in walk_nodes(tree.root_node)
            if node.type in {"line_comment", "block_comment"}
        ),
        key=lambda node: node.start_byte,
    )
    result = bytearray()
    offset = 0
    for comment in comments:
        result.extend(source[offset : comment.start_byte])
        if comment.type == "block_comment":
            comment_text = source[comment.start_byte : comment.end_byte].decode("utf-8")
            result.extend(
                "".join(
                    character if character in "\r\n" else " "
                    for character in comment_text
                ).encode("utf-8")
            )
        offset = comment.end_byte
    result.extend(source[offset:])
    return result.decode("utf-8")


if os.environ.get("DISPLAY", "") == "":
    print("no display found. Using :0.0")
    os.environ.__setitem__("DISPLAY", ":0.0")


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


def read_all_files(root_dir: Path, emit: Callable[[str], None]) -> dict[Path, bytes]:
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
        if (
            name_entry is None
            or name_entry[0] != 1
            or not isinstance(name_entry[1], bytes)
        ):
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

        source = remove_comments(code.decode("utf-8", errors="replace"))
        tree = parse_java(source)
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
        raise ValueError(
            "Choose a Java source file, compiled class, folder, or JAR archive."
        )

    emit(f"Reading Java source and compiled class files from {root_dir}")
    file_contents = read_all_files(root_dir, emit)
    if not file_contents:
        emit(f"No Java source or compiled class files found in {root_dir}")
        return

    emit(f"Found {len(file_contents)} Java file(s).")
    identify_classes(file_contents, emit)
    source_block_names = set()
    block_files = []
    for file_path, code in file_contents.items():
        if file_path.suffix.lower() != ".java":
            continue
        tree = parse_java(code.decode("utf-8", errors="replace"))
        package_node = next(
            (node for node in walk_nodes(tree.root_node) if node.type == "package_declaration"),
            None,
        )
        package_name = (
            package_node.named_children[0].text.decode("utf-8")
            if package_node is not None and package_node.named_children
            else ""
        )
        classes = [
            node
            for node in walk_nodes(tree.root_node)
            if node.type == "class_declaration" and extends_block(node)
        ]
        if classes:
            block_files.append(file_path)
            for class_node in classes:
                name_node = class_node.child_by_field_name("name")
                if name_node is None:
                    continue
                name = name_node.text.decode("utf-8")
                source_block_names.add(f"{package_name}.{name}" if package_name else name)

    for file_path, code in file_contents.items():
        if file_path.suffix.lower() != ".class":
            continue
        try:
            class_name, superclass = identify_compiled_class(code)
        except ValueError:
            continue
        if (
            superclass is not None
            and superclass.rsplit(".", 1)[-1] == "Block"
            and class_name not in source_block_names
        ):
            block_files.append(file_path)

    for block_file in block_files:
        try:
            block = convert_block(block_file, emit)
        except (OSError, ValueError, KeyError, TypeError) as error:
            emit(f"Skipping block conversion for {block_file}: {error}")
            continue
        block_data = {
            "file": str(block_file),
            "blockstates": [
                {
                    "name": state.name,
                    "type": state.type,
                    "allowed": state.allowed,
                }
                for state in block.blockstates
            ],
        }
        emit("Block data:")
        emit(json.dumps(block_data, indent=2))
    emit("Analysis complete.")


class IdentifyApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root

        root.title("Catalyst - Java Identifier")
        root.geometry("850x650")
        root.minsize(600, 450)

        container = ttk.Frame(root, padding=16)
        container.pack(fill=tk.BOTH, expand=True)

        ttk.Label(
            container,
            text="Catalyst Java Identifier",
            font=("TkDefaultFont", 18, "bold"),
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

        self.run_button = ttk.Button(
            self.form, text="Start analysis", command=self.start
        )
        self.run_button.grid(row=2, column=1, sticky=tk.W, pady=(8, 0))

        self.terminal = Terminal(container, on_done=self.on_terminal_done)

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

    def start(self) -> None:
        input_value = self.input_entry.get().strip()
        if not input_value:
            self.terminal.append("Choose a Java/.class file, folder, or JAR to begin.")
            return

        input_path = Path(input_value).expanduser()
        output_value = self.output_entry.get().strip()
        output_dir = Path(output_value).expanduser() if output_value else None
        self.run_button.configure(state=tk.DISABLED)
        self.terminal.append(f"Starting analysis for {input_path}")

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
                self.terminal.emit,
            )
        except (OSError, ValueError, zipfile.BadZipFile) as error:
            self.terminal.emit(f"Error: {error}")
            self.terminal.finish("error")
        else:
            self.terminal.finish("success")

    def on_terminal_done(self, status: str) -> None:
        self.run_button.configure(state=tk.NORMAL)
        if status == "success":
            self.form.pack_forget()


def main(argv: list[str] | None = None) -> int:
    argument_parser = argparse.ArgumentParser(
        description="Identify Java classes in a source file, class file, folder, or JAR."
    )
    argument_parser.add_argument(
        "input_path",
        nargs="?",
        type=Path,
        help="Java source/class file, folder, or JAR to analyze",
    )
    argument_parser.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        help="directory to extract a JAR into (defaults to a sibling folder)",
    )
    arguments = argument_parser.parse_args(argv)

    if arguments.input_path is not None:
        try:
            run_job(arguments.input_path.expanduser(), arguments.output_dir, print)
        except (OSError, ValueError, zipfile.BadZipFile) as error:
            print(f"Error: {error}", file=sys.stderr)
            return 1
        return 0

    root = tk.Tk()
    IdentifyApp(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
