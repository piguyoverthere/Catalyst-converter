import struct
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

from catalyst import convert_block, remove_comments, run_job


def test_remove_comments_preserves_urls_in_strings():
    source = 'String url = "https://example.com/a//b"; // trailing comment'

    assert remove_comments(source) == 'String url = "https://example.com/a//b"; '


def test_remove_comments_removes_line_and_block_comments():
    source = """class Example {
    int value = 1 /* block comment */;
    // line comment
    int other = 2;
}"""

    assert (
        remove_comments(source)
        == """class Example {
    int value = 1                    ;
    
    int other = 2;
}"""
    )


def test_remove_comments_preserves_characters_and_text_blocks():
    source = r'''char slash = '/';
String text = """
// not a comment
/* not a comment either */
""";
// comment'''

    assert (
        remove_comments(source)
        == r'''char slash = '/';
String text = """
// not a comment
/* not a comment either */
""";
'''
    )


def test_remove_comments_preserves_utf8_outside_comments():
    source = "String name = \"café\"; /* commentaire ☕ */ // fin"

    expected = 'String name = "café"; '
    expected += " " * len("/* commentaire ☕ */")
    expected += " "
    assert remove_comments(source) == expected


def test_convert_block_discovers_model_texture_and_output_paths(tmp_path: Path):
    java_file = tmp_path / "src/main/java/example/CrystalBlock.java"
    java_file.parent.mkdir(parents=True)
    java_file.write_text(
        (
            'public class CrystalBlock extends Block { '
            'BLOCKS.register("crystal", CrystalBlock::new); }'
        ),
        encoding="utf-8",
    )

    assets = tmp_path / "src/main/resources/assets/testmod"
    (assets / "blockstates").mkdir(parents=True)
    (assets / "blockstates/crystal.json").write_text(
        '{"variants":{"":{"model":"testmod:block/crystal"}}}',
        encoding="utf-8",
    )
    (assets / "models/block").mkdir(parents=True)
    (assets / "models/block/crystal.json").write_text(
        '{"textures":{"all":"testmod:block/crystal"},"elements":[]}',
        encoding="utf-8",
    )
    (assets / "textures/block").mkdir(parents=True)
    (assets / "textures/block/crystal.png").write_bytes(
        b"\x89PNG\r\n\x1a\n" + b"\x00" * 8 + b"\x00\x00\x00\x20" + b"\x00\x00\x00\x10"
    )
    messages = []

    block = convert_block(java_file, messages.append)

    output = tmp_path / "build/bedrock/geometry/testmod/crystal.geo.json"
    assert output.is_file()
    assert block.blockstates == []
    assert messages == [f"Converted 0 cubes -> {output}"]

    class_file = tmp_path / "build/classes/java/main/example/CrystalBlock.class"
    class_file.parent.mkdir(parents=True)
    class_name = b"example/CrystalBlock"
    class_file.write_bytes(
        b"\xca\xfe\xba\xbe"
        + struct.pack(">HHH", 0, 52, 3)
        + b"\x01"
        + struct.pack(">H", len(class_name))
        + class_name
        + b"\x07\x00\x01"
        + struct.pack(">HHH", 0x21, 2, 0)
    )

    compiled_block = convert_block(class_file, messages.append)

    assert compiled_block.blockstates == []
    assert messages[-1] == f"Converted 0 cubes -> {output}"


def test_convert_block_finds_jar_root_assets_directory(tmp_path: Path):
    extracted = tmp_path / "extracted"
    java_file = extracted / "com/example/CrystalBlock.java"
    java_file.parent.mkdir(parents=True)
    java_file.write_text(
        'public class CrystalBlock extends Block { BLOCKS.register("crystal", CrystalBlock::new); }',
        encoding="utf-8",
    )

    assets = extracted / "assets/testmod"
    (assets / "blockstates").mkdir(parents=True)
    (assets / "blockstates/crystal.json").write_text(
        '{"variants":{"":{"model":"testmod:block/crystal"}}}',
        encoding="utf-8",
    )
    (assets / "models/block").mkdir(parents=True)
    (assets / "models/block/crystal.json").write_text(
        '{"textures":{"all":"testmod:block/crystal"},"elements":[]}',
        encoding="utf-8",
    )
    (assets / "textures/block").mkdir(parents=True)
    (assets / "textures/block/crystal.png").write_bytes(
        b"\x89PNG\r\n\x1a\n" + b"\x00" * 8 + b"\x00\x00\x00\x20" + b"\x00\x00\x00\x10"
    )

    block = convert_block(java_file)

    output = extracted / "build/bedrock/geometry/testmod/crystal.geo.json"
    assert output.is_file()
    assert block.blockstates == []


def test_run_job_converts_all_block_files_and_emits_block_data(tmp_path, monkeypatch):
    source_root = tmp_path / "src"
    source_root.mkdir()
    first_block = source_root / "FirstBlock.java"
    first_block.write_text(
        "package example; class FirstBlock extends Block {}",
        encoding="utf-8",
    )
    second_block = source_root / "SecondBlock.java"
    second_block.write_text(
        "package example; class SecondBlock extends Block {}",
        encoding="utf-8",
    )
    not_a_block = source_root / "NotABlock.java"
    not_a_block.write_text(
        "package example; class NotABlock extends Item {}",
        encoding="utf-8",
    )
    compiled_root = tmp_path / "compiled/example"
    compiled_root.mkdir(parents=True)

    def compiled_class(name):
        class_name = f"example/{name}".encode()
        superclass_name = b"net/minecraft/world/level/block/Block"
        constant_pool = (
            b"\x01"
            + struct.pack(">H", len(class_name))
            + class_name
            + b"\x07\x00\x01"
            + b"\x01"
            + struct.pack(">H", len(superclass_name))
            + superclass_name
            + b"\x07\x00\x03"
        )
        return (
            b"\xca\xfe\xba\xbe"
            + struct.pack(">HHH", 0, 52, 5)
            + constant_pool
            + struct.pack(">HHH", 0x21, 2, 4)
        )

    (compiled_root / "FirstBlock.class").write_bytes(compiled_class("FirstBlock"))
    compiled_only = compiled_root / "CompiledBlock.class"
    compiled_only.write_bytes(compiled_class("CompiledBlock"))

    calls = []

    def convert(path, emit):
        calls.append(path)
        return SimpleNamespace(
            blockstates=[
                SimpleNamespace(name="active", type="Boolean", allowed=[False, True])
            ]
        )

    monkeypatch.setattr("catalyst.convert_block", convert)
    messages = []

    run_job(tmp_path, None, messages.append)

    assert calls == [first_block, second_block, compiled_only]
    assert "Block data:" in messages
    assert any('"name": "active"' in message for message in messages)
    assert any('"allowed": [' in message for message in messages)
