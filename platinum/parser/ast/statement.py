from platinum.parser.ast.node import Node


class Statement(Node):
    """Base class for all statements.

    Every statement may carry a visibility modifier (``pub``, ``priv``,
    ``prot``; default ``pub``) and Rust-style attributes (``@derive(...)``).
    The parser rebinds these per instance; the class-level defaults are
    never mutated in place.
    """

    visibility: str = "pub"
    attributes: list = []
