class Direction:
    """Enum for representing directions."""
    NORTH = 'north'
    EAST = 'east'
    SOUTH = 'south'
    WEST = 'west'
    UP = 'up'
    DOWN = 'down'

    @classmethod
    def values(cls):
        return [cls.NORTH, cls.EAST, cls.SOUTH, cls.WEST, cls.UP, cls.DOWN]


class HorizontalDirection:
    """Enum for the horizontal direction values."""
    NORTH = 'north'
    EAST = 'east'
    SOUTH = 'south'
    WEST = 'west'

    @classmethod
    def values(cls):
        return [cls.NORTH, cls.EAST, cls.SOUTH, cls.WEST]


class Axis:
    """Enum for block axes."""
    X = 'x'
    Y = 'y'
    Z = 'z'

    @classmethod
    def values(cls):
        return [cls.X, cls.Y, cls.Z]


class Half:
    TOP = 'top'
    BOTTOM = 'bottom'

    @classmethod
    def values(cls):
        return [cls.TOP, cls.BOTTOM]


class SlabType:
    TOP = 'top'
    BOTTOM = 'bottom'
    DOUBLE = 'double'

    @classmethod
    def values(cls):
        return [cls.TOP, cls.BOTTOM, cls.DOUBLE]


class StairsShape:
    STRAIGHT = 'straight'
    INNER_LEFT = 'inner_left'
    INNER_RIGHT = 'inner_right'
    OUTER_LEFT = 'outer_left'
    OUTER_RIGHT = 'outer_right'

    @classmethod
    def values(cls):
        return [
            cls.STRAIGHT,
            cls.INNER_LEFT,
            cls.INNER_RIGHT,
            cls.OUTER_LEFT,
            cls.OUTER_RIGHT,
        ]


class DoorHingeSide:
    LEFT = 'left'
    RIGHT = 'right'

    @classmethod
    def values(cls):
        return [cls.LEFT, cls.RIGHT]


class WallSide:
    NONE = 'none'
    LOW = 'low'
    TALL = 'tall'

    @classmethod
    def values(cls):
        return [cls.NONE, cls.LOW, cls.TALL]


class RedstoneSide:
    UP = 'up'
    SIDE = 'side'
    NONE = 'none'

    @classmethod
    def values(cls):
        return [cls.UP, cls.SIDE, cls.NONE]


class RailShape:
    NORTH_SOUTH = 'north_south'
    EAST_WEST = 'east_west'
    ASCENDING_EAST = 'ascending_east'
    ASCENDING_WEST = 'ascending_west'
    ASCENDING_NORTH = 'ascending_north'
    ASCENDING_SOUTH = 'ascending_south'
    SOUTH_EAST = 'south_east'
    SOUTH_WEST = 'south_west'
    NORTH_WEST = 'north_west'
    NORTH_EAST = 'north_east'

    @classmethod
    def values(cls):
        return [
            cls.NORTH_SOUTH,
            cls.EAST_WEST,
            cls.ASCENDING_EAST,
            cls.ASCENDING_WEST,
            cls.ASCENDING_NORTH,
            cls.ASCENDING_SOUTH,
            cls.SOUTH_EAST,
            cls.SOUTH_WEST,
            cls.NORTH_WEST,
            cls.NORTH_EAST,
        ]


class ComparatorMode:
    COMPARE = 'compare'
    SUBTRACT = 'subtract'

    @classmethod
    def values(cls):
        return [cls.COMPARE, cls.SUBTRACT]


class ChestType:
    SINGLE = 'single'
    LEFT = 'left'
    RIGHT = 'right'

    @classmethod
    def values(cls):
        return [cls.SINGLE, cls.LEFT, cls.RIGHT]


class PistonType:
    NORMAL = 'normal'
    STICKY = 'sticky'

    @classmethod
    def values(cls):
        return [cls.NORMAL, cls.STICKY]


class AttachFace:
    FLOOR = 'floor'
    WALL = 'wall'
    CEILING = 'ceiling'

    @classmethod
    def values(cls):
        return [cls.FLOOR, cls.WALL, cls.CEILING]


class Tilt:
    NONE = 'none'
    UNSTABLE = 'unstable'
    PARTIAL = 'partial'
    FULL = 'full'

    @classmethod
    def values(cls):
        return [cls.NONE, cls.UNSTABLE, cls.PARTIAL, cls.FULL]


BLOCKSTATE_ENUMS = {
    enum_class.__name__: enum_class
    for enum_class in (
        Direction,
        HorizontalDirection,
        Axis,
        Half,
        SlabType,
        StairsShape,
        DoorHingeSide,
        WallSide,
        RedstoneSide,
        RailShape,
        ComparatorMode,
        ChestType,
        PistonType,
        AttachFace,
        Tilt,
    )
}