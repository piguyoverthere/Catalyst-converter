import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

from constructors.block import Block, _extract_blockstates


class Terminal:
    pass


def test_extracts_enum_property_allowed_values(tmp_path: Path):
    java_file = tmp_path / "Example.java"
    java_file.write_text(
        """
public class Example extends Block {
    public static final EnumProperty<Direction> FACING =
        EnumProperty.create("facing", Direction.class);

    protected void createBlockStateDefinition(
        StateDefinition.Builder<Block, BlockState> builder
    ) {
        builder.add(FACING);
    }
}
""",
        encoding="utf-8",
    )

    block = Block()
    _extract_blockstates(java_file, block, Terminal())

    assert len(block.blockstates) == 1
    assert block.blockstates[0].name == "facing"
    assert block.blockstates[0].type == "String"
    assert block.blockstates[0].allowed == [
        "north",
        "east",
        "south",
        "west",
        "up",
        "down",
    ]


def test_extracts_horizontal_direction_property_allowed_values(tmp_path: Path):
    java_file = tmp_path / "Example.java"
    java_file.write_text(
        """
public class Example extends Block {
    public static final DirectionProperty FACING =
        DirectionProperty.create("facing", Direction.Plane.HORIZONTAL);

    protected void createBlockStateDefinition(
        StateDefinition.Builder<Block, BlockState> builder
    ) {
        builder.add(FACING);
    }
}
""",
        encoding="utf-8",
    )

    block = Block()
    _extract_blockstates(java_file, block, Terminal())

    assert len(block.blockstates) == 1
    assert block.blockstates[0].allowed == ["north", "east", "south", "west"]


def test_ignores_comments_and_strings_when_extracting_blockstates(tmp_path: Path):
    java_file = tmp_path / "Example.java"
    java_file.write_text(
        """
public class Example extends Block {
    // BooleanProperty CLOSED = BooleanProperty.create("closed", false);
    String example = "builder.add(CLOSED);";
    public static final BooleanProperty OPEN =
        BooleanProperty.create("open", false);

    protected void createBlockStateDefinition(Builder<Block, BlockState> builder) {
        builder.add(OPEN);
    }
}
""",
        encoding="utf-8",
    )

    block = Block()
    _extract_blockstates(java_file, block, Terminal())

    assert [(state.name, state.type, state.allowed) for state in block.blockstates] == [
        ("open", "Boolean", [False, True])
    ]
