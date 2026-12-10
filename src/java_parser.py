import tree_sitter_java as tsjava
from tree_sitter import Language, Node, Parser, Tree

JAVA_LANGUAGE = Language(tsjava.language())


def parse_java(source: str | bytes) -> Tree:
    parser = Parser(JAVA_LANGUAGE)
    if isinstance(source, str):
        source = source.encode("utf-8")
    return parser.parse(source)


def walk_nodes(node: Node):
    pending = [node]
    while pending:
        current = pending.pop()
        yield current
        pending.extend(reversed(current.named_children))


def type_name(node: Node | None) -> str | None:
    if node is None:
        return None
    if node.type in {"identifier", "type_identifier"}:
        return node.text.decode("utf-8")
    if node.type in {"scoped_identifier", "scoped_type_identifier"}:
        return type_name(node.child_by_field_name("name"))
    if node.type == "generic_type":
        return type_name(node.child_by_field_name("type"))
    return None


def extends_block(node: Node) -> bool:
    superclass = node.child_by_field_name("superclass")
    if superclass is None or not superclass.named_children:
        return False
    return type_name(superclass.named_children[0]) == "Block"
