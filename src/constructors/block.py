import json
import tkinter
import tkinter.messagebox
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import Literal, get_args

import terminal
from background_info.enums import BLOCKSTATE_ENUMS, Direction, HorizontalDirection
from java_parser import extends_block, parse_java, type_name, walk_nodes

AllowedBlockStateTypes = Literal["String", "Boolean", "Integer", "str", "bool", "int"]


def _arguments(node) -> list:
    arguments = node.child_by_field_name("arguments")
    return arguments.named_children if arguments is not None else []


def _invocations(node, method_name: str):
    return (
        candidate
        for candidate in walk_nodes(node)
        if candidate.type == "method_invocation"
        and (name := candidate.child_by_field_name("name")) is not None
        and name.text.decode("utf-8") == method_name
    )


def _extract_blockstates(
    java_path: Path,
    block,
    Terminal: terminal.Terminal | Callable[[str], None],
) -> None:
    tree = parse_java(java_path.read_bytes())
    block_classes = [
        node
        for node in walk_nodes(tree.root_node)
        if node.type == "class_declaration" and extends_block(node)
    ]
    if not block_classes:
        raise ValueError(f"{java_path} does not declare a class extending Block")

    for class_node in block_classes:
        body = class_node.child_by_field_name("body")
        if body is None:
            continue

        declarations = {}
        for field_declaration in body.named_children:
            if field_declaration.type != "field_declaration":
                continue
            property_type_node = field_declaration.child_by_field_name("type")
            if property_type_node is None:
                continue
            if property_type_node.type == "generic_type":
                property_type_node = property_type_node.named_children[0]
            property_type = type_name(property_type_node)
            if property_type is None or not property_type.endswith("Property"):
                continue
            for declarator in field_declaration.named_children:
                if declarator.type != "variable_declarator":
                    continue
                field_node = declarator.child_by_field_name("name")
                initializer = declarator.child_by_field_name("value")
                if field_node is None or initializer is None:
                    continue
                create_call = next(_invocations(initializer, "create"), None)
                if create_call is not None:
                    declarations[field_node.text.decode("utf-8")] = (
                        property_type,
                        _arguments(create_call),
                    )

        for method in body.named_children:
            if (
                method.type != "method_declaration"
                or (name := method.child_by_field_name("name")) is None
                or name.text.decode("utf-8") != "createBlockStateDefinition"
            ):
                continue
            method_body = method.child_by_field_name("body")
            if method_body is None:
                continue
            for invocation in _invocations(method_body, "add"):
                receiver = invocation.child_by_field_name("object")
                if receiver is None or receiver.text.decode("utf-8") != "builder":
                    continue
                for field_node in _arguments(invocation):
                    declaration = declarations.get(field_node.text.decode("utf-8"))
                    if declaration is None:
                        continue
                    property_type, arguments = declaration
                    field = field_node.text.decode("utf-8")

                    java_name = field.lower()
                    if arguments and arguments[0].type == "string_literal":
                        java_name = arguments[0].text.decode("utf-8")[1:-1]

                    if property_type == "BooleanProperty":
                        state_type = "Boolean"
                        allowed = [False, True]
                    elif property_type == "IntegerProperty":
                        state_type = "Integer"
                        if len(arguments) >= 3:
                            numeric_values = [
                                argument.text.decode("utf-8").replace("_", "")
                                for argument in arguments[1:3]
                            ]
                            if all(value.lstrip("-").isdecimal() for value in numeric_values):
                                minimum, maximum = map(int, numeric_values)
                                allowed = list(range(minimum, maximum + 1))
                            else:
                                allowed = []
                        else:
                            allowed = []
                    elif property_type == "EnumProperty":
                        state_type = "String"
                        allowed = []
                        if len(arguments) >= 2:
                            enum_class_node = arguments[1].named_children[0]
                            enum_name = type_name(enum_class_node)
                            enum_class = (
                                BLOCKSTATE_ENUMS.get(enum_name.rsplit(".", 1)[-1])
                                if enum_name is not None
                                else None
                            )
                            if enum_class is not None:
                                allowed = enum_class.values()
                    elif property_type == "DirectionProperty":
                        state_type = "String"
                        explicit_directions = []
                        for argument in arguments[1:]:
                            for direction_node in walk_nodes(argument):
                                if direction_node.type != "field_access":
                                    continue
                                receiver = direction_node.child_by_field_name("object")
                                direction_field = direction_node.child_by_field_name("field")
                                if (
                                    receiver is not None
                                    and receiver.text.decode("utf-8") == "Direction"
                                    and direction_field is not None
                                ):
                                    direction_name = direction_field.text.decode("utf-8")
                                    if hasattr(Direction, direction_name):
                                        explicit_directions.append(
                                            getattr(Direction, direction_name)
                                        )
                        allowed = (
                            explicit_directions
                            if explicit_directions
                            else HorizontalDirection.values()
                        )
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
        
