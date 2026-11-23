from abc import ABC, abstractmethod


class Node(ABC):
    """Base class of every AST node.

    Example:
        Every concrete node (``IfStatement``, ``BinaryExpression``, ...) is a
        ``Node``; ``str(node)`` renders it back to source-like text, e.g.
        ``str(BinaryExpression(...))`` gives ``(1 + 2)``.
    """

    @abstractmethod
    def __init__(self):
        pass

    @abstractmethod
    def __str__(self) -> str:
        pass