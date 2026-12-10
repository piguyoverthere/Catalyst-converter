import json
import re
import tkinter
import tkinter.messagebox
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import Literal, get_args

import terminal
from background_info.enums import BLOCKSTATE_ENUMS, Direction, HorizontalDirection

AllowedBlockStateTypes = Literal["String", "Boolean", "Integer", "str", "bool", "int"]


def _split_java_arguments(arguments: str) -> list[str]:
    parts = []
    start = 0
    depth = 0
    in_string = False
    escaped = False

    for index, character in enumerate(arguments):
        if in_string:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                in_string = False
        elif character == '"':
            in_string = True
        elif character in "(<{":
            depth += 1
        elif character in ")>}":
            depth -= 1
        elif character == "," and depth == 0:
            parts.append(arguments[start:index].strip())
            start = index + 1

    if arguments[start:].strip():
        parts.append(arguments[start:].strip())
    return parts


def _extract_blockstates(
    java_path: Path,
    block,
    Terminal: terminal.Terminal | Callable[[str], None],
) -> None:
    source = java_path.read_text(encoding="utf-8")
    if not re.search(r"\bextends\s+(?:[\w$]+\.)*Block\b", source):
        raise ValueError(f"{java_path} does not declare a class extending Block")

    property_declaration = re.compile(
        r"\b(?P<property_type>[A-Za-z_$][\w$]*Property)\s*"
        r"(?:<[^;=]+?>\s*)?(?P<field>[A-Za-z_$][\w$]*)\s*=\s*"
        r"(?P<initializer>[^;]+);"
    )
    declarations = {
        match.group("field"): match for match in property_declaration.finditer(source)
    }
    registered_properties = re.findall(
        r"\bbuilder\s*\.\s*add\s*\(([^;]*?)\)\s*;", source, re.DOTALL
    )
    for property_list in registered_properties:
        for field in _split_java_arguments(property_list):
            declaration = declarations.get(field)
            if declaration is None:
                continue

            property_type = declaration.group("property_type")
            initializer = declaration.group("initializer")
            create_call = re.search(r"\.create\s*\((.*)\)", initializer)
            arguments = (
                _split_java_arguments(create_call.group(1)) if create_call else []
            )
            java_name = (
                re.fullmatch(r'"([^"]+)"', arguments[0]).group(1)
                if arguments and re.fullmatch(r'"([^"]+)"', arguments[0])
                else field.lower()
            )

            if property_type == "BooleanProperty":
                state_type = "Boolean"
                allowed = [False, True]
            elif property_type == "IntegerProperty":
                state_type = "Integer"
                if len(arguments) >= 3 and all(
                    re.fullmatch(r"\d+", value) for value in arguments[1:3]
                ):
                    minimum, maximum = map(int, arguments[1:3])
                    allowed = list(range(minimum, maximum + 1))
                else:
                    allowed = []
            elif property_type == "EnumProperty":
                state_type = "String"
                allowed = []
                if len(arguments) >= 2:
                    enum_name = re.sub(r"\.class$", "", arguments[1]).strip()
                    enum_name = enum_name.rsplit(".", 1)[-1]
                    enum_class = BLOCKSTATE_ENUMS.get(enum_name)
                    if enum_class is not None:
                        allowed = enum_class.values()
            elif property_type == "DirectionProperty":
                state_type = "String"
                explicit_directions = []
                for argument in arguments[1:]:
                    direction_match = re.search(
                        r"\b(?:Direction)\.([A-Z]+)\b", argument
                    )
                    if direction_match:
                        direction_name = direction_match.group(1)
                        if hasattr(Direction, direction_name):
                            direction_enum = getattr(Direction, direction_name)
                            explicit_directions.append(direction_enum)
                if explicit_directions:
                    allowed = explicit_directions
                else:
                    allowed = HorizontalDirection.values()
            else:
                state_type = "String"
                allowed = []

            BlockState(block, state_type, allowed, Terminal, name=java_name)


class BlockState:
    def __init__(
        self,
        block,
        type: AllowedBlockStateTypes,
        allowed,
        Terminal: terminal.Terminal | Callable[[str], None],
        *,
        name: str = "",
    ):
        self.block = block
        if type not in get_args(AllowedBlockStateTypes):
            error = ValueError(
                f"Error 422: The blockstate's type was not recognized as a valid type. "
                f"Blockstate ID: {self}"
            )
            try:
                raise error
            except ValueError:
                traceback_text = "".join(traceback.format_exc())
                try:
                    tkinter.messagebox.showerror(
                        "Invalid blockstate type",
                        f"{error}\n\nTraceback:\n{traceback_text}",
                    )
                except tkinter.TclError:
                    # GUI dialogs are unavailable in headless/CLI environments.
                    pass
                raise

        block.blockstates.append(self)
        self.name = name
        self.type = type
        self.allowed = allowed
        self.terminal = Terminal


class Block:
    def __init__(self):
        self.blockstates: list[BlockState] = []

    @classmethod
    def createFromJava(
        cls,
        model_javapath,
        model_scale_x,
        model_scale_y,
        *,
        geometry_identifier,
        texture_width,
        texture_height,
        bedrock_geo_path,
        block_javapath=None,
        emit: Callable[[str], None] = print,
    ):
        block = cls()
        if block_javapath is not None:
            _extract_blockstates(Path(block_javapath), block, emit)

        with open(model_javapath, "r", encoding="utf-8") as f:
            java_model = json.load(f)

        elements = java_model.get("elements", [])
        bedrock_cubes = []

        for element in elements:
            from_pos = element["from"]
            to_pos = element["to"]

            # 1. Compute dimensions and mirror/center X & Z for Bedrock
            size = [
                to_pos[0] - from_pos[0],
                to_pos[1] - from_pos[1],
                to_pos[2] - from_pos[2],
            ]
            origin = [
                -to_pos[0] + 8,
                from_pos[1],
                from_pos[2] - 8,
            ]

            cube = {
                "origin": origin,
                "size": size,
                "uv": {},
            }

            # 2. Convert rotation and pivot if present
            if "rotation" in element:
                rot = element["rotation"]
                axis = rot["axis"]
                angle = rot["angle"]
                java_pivot = rot.get("origin", [8, 8, 8])

                bedrock_pivot = [
                    -java_pivot[0] + 8,
                    java_pivot[1],
                    java_pivot[2] - 8,
                ]

                # Negate Y and Z angles due to X-axis mirroring
                bedrock_rot = [0, 0, 0]
                if axis == "x":
                    bedrock_rot[0] = angle
                elif axis == "y":
                    bedrock_rot[1] = -angle
                elif axis == "z":
                    bedrock_rot[2] = -angle

                cube["pivot"] = bedrock_pivot
                cube["rotation"] = bedrock_rot

            # 3. Map faces and UVs (swap east and west due to X mirror)
            java_faces = element.get("faces", {})
            face_swap = {
                "north": "north",
                "south": "south",
                "east": "west",
                "west": "east",
                "up": "up",
                "down": "down",
            }

            for java_face, bedrock_face in face_swap.items():
                if java_face not in java_faces:
                    continue

                face_data = java_faces[java_face]
                # Default full-face UV [0, 0, 16, 16] if omitted in Java JSON
                u1, v1, u2, v2 = face_data.get("uv", [0, 0, 16, 16])

                # Scale from Java's 0-16 UV space to Bedrock's pixel texture space

                uv_x = u1 * model_scale_x
                uv_y = v1 * model_scale_y
                uv_w = (u2 - u1) * model_scale_x
                uv_h = (v2 - v1) * model_scale_y

                # Flip horizontal UV on east/west when mirrored
                if bedrock_face in ("east", "west"):
                    uv_x = u2 * model_scale_x
                    uv_w = (u1 - u2) * model_scale_x

                face_entry = {
                    "uv": [uv_x, uv_y],
                    "uv_size": [uv_w, uv_h],
                }

                if "rotation" in face_data:
                    face_entry["uv_rotation"] = face_data["rotation"]

                cube["uv"][bedrock_face] = face_entry

            bedrock_cubes.append(cube)

        # Assemble Bedrock 1.12.0 geometry JSON
        bedrock_geo = {
            "format_version": "1.12.0",
            "minecraft:geometry": [
                {
                    "description": {
                        "identifier": geometry_identifier,
                        "texture_width": texture_width,
                        "texture_height": texture_height,
                        "visible_bounds_width": 2,
                        "visible_bounds_height": 2.5,
                        "visible_bounds_offset": [0, 0.75, 0],
                    },
                    "bones": [
                        {
                            "name": "root",
                            "pivot": [0, 0, 0],
                            "cubes": bedrock_cubes,
                        }
                    ],
                }
            ],
        }

        Path(bedrock_geo_path).parent.mkdir(parents=True, exist_ok=True)
        with open(bedrock_geo_path, "w", encoding="utf-8") as f:
            json.dump(bedrock_geo, f, indent=2)

        emit(f"Converted {len(bedrock_cubes)} cubes -> {bedrock_geo_path}")
        return block

    def construct_bedrock(self) -> json:
        format_version = "1.12.0"
        
