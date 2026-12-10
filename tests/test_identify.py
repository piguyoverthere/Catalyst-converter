import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

from catalyst import convert_block, remove_comments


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
