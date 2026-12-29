"""Values passed across the boundary with the trusted host application."""

from collections.abc import Collection, Iterable
from dataclasses import dataclass, fields


def check_id(value: str) -> str:
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        raise ValueError("IDs must be nonblank strings without NUL characters")
    return value


def checked_ids(values: Collection[str]) -> frozenset[str]:
    if isinstance(values, (str, bytes)) or not isinstance(values, Collection):
        raise TypeError("expected a collection of IDs, such as a set")
    return frozenset(check_id(value) for value in values)


@dataclass(frozen=True)
class Principal:
    """A user authenticated by the host in one tenant."""

    tenant_id: str
    user_id: str

    def __post_init__(self):
        check_id(self.tenant_id)
        check_id(self.user_id)


@dataclass(frozen=True, kw_only=True)
class Policy:
    """A document is private until granted. Any matching deny takes priority."""

    allow_users: Collection[str] = frozenset()
    allow_groups: Collection[str] = frozenset()
    deny_users: Collection[str] = frozenset()
    deny_groups: Collection[str] = frozenset()

    def __post_init__(self):
        for field in fields(self):
            object.__setattr__(self, field.name, checked_ids(getattr(self, field.name)))


@dataclass(frozen=True)
class Chunk:
    """A passage and its embedding in the index's vector space."""

    text: str
    vector: Iterable[float]


@dataclass(frozen=True)
class Hit:
    """One permitted chunk, identified by document and zero-based position."""

    document_id: str
    position: int
    text: str
    score: float
