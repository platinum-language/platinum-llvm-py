from dataclasses import dataclass


@dataclass(frozen=True)
class NamePath:
    """A ``::``-separated path, immutable.

    Examples:
        ``std::io`` -> ``NamePath(("std", "io"))``, prints as ``std::io``.
        ``main`` -> ``NamePath(("main",))``.
    """

    parts: tuple[str, ...]

    def __str__(self) -> str:
        return "::".join(self.parts)