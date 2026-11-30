import argparse
import zipfile
from pathlib import Path

import tree_sitter_java as tsjava
from tree_sitter import Language, Parser, Query, QueryCursor

import tkinter as tk
from PIL import Image, ImageTk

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

ui = tk.Tk()
ui.title("Catalyst")

logo_path = Path(__file__).resolve().parent.parent / "logo.png"
logo_pil = Image.open(logo_path)
logo_tk = ImageTk.PhotoImage(logo_pil)

logo = tk.Label(ui, image=logo_tk)
logo.image = logo_tk
logo.pack(padx=20, pady=20)
ui.mainloop()

jar_path = Path("path/to/app.jar")
output_dir = Path("path/to/extracted_jar")

output_dir.mkdir(parents=True, exist_ok=True)

with zipfile.ZipFile(jar_path, "r") as jar:
    jar.extractall(output_dir)


def read_all_files(root_dir: Path) -> dict[Path, bytes]:
    if root_dir.is_file():
        paths = [root_dir] if root_dir.suffix.lower() == ".java" else []
    else:
        paths = sorted(root_dir.rglob("*.java"))

    file_contents = {}
    for path in paths:
        try:
            file_contents[path] = path.read_bytes()
        except OSError as error:
            print(f"Skipping {path}: {error}")

    return file_contents


def identify_classes(file_contents: dict[Path, bytes]) -> None:
    for file_path, code in file_contents.items():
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
            print(f"{file_path}: {class_name} extends {superclass}")


def main() -> None:
    argument_parser = argparse.ArgumentParser(
        description="Identify Java classes and their superclasses."
    )
    argument_parser.add_argument(
        "root_dir",
        nargs="?",
        type=Path,
        default=Path.cwd(),
        help="directory to scan (defaults to the current directory)",
    )
    args = argument_parser.parse_args()

    if not args.root_dir.is_dir() and not args.root_dir.is_file():
        argument_parser.error(f"{args.root_dir} does not exist")

    file_contents = read_all_files(args.root_dir)
    if not file_contents:
        print(f"No Java files found in {args.root_dir}")
        return

    identify_classes(file_contents)


if __name__ == "__main__":
    main()
