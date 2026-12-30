"""SQLite-backed document index. Use one Index per thread."""

import sqlite3
from collections.abc import Collection, Iterable
from contextlib import closing
from functools import partial
from os import PathLike
from pathlib import Path
from typing import Self

from ._sql import READABLE, SCHEMA, SEARCH
from ._vectors import cosine, encode, unit_vector
from .models import Chunk, Hit, Policy, Principal, check_id, checked_ids

_NO_GRANTS = Policy()


def _identity(principal: Principal) -> dict[str, str]:
    if not isinstance(principal, Principal):
        raise TypeError("expected an authenticated Principal")
    return {"tenant": principal.tenant_id, "user": principal.user_id}


class Index:
    """Store pre-embedded chunks and enforce the current policy of their parent."""

    def __init__(self, path: str | PathLike = ":memory:", *, model: str, dimensions: int):
        check_id(model)
        if type(dimensions) is not int or dimensions < 1:
            raise ValueError("dimensions must be a positive integer")
        self._dimensions = dimensions
        # Start transactions on the first write. Each standalone SELECT gets a
        # fresh snapshot, even when another connection changes the rules.
        self._db = sqlite3.connect(
            path,
            autocommit=sqlite3.LEGACY_TRANSACTION_CONTROL,
            isolation_level="IMMEDIATE",
        )
        try:
            # Keep application callbacks out of schema expressions and triggers.
            self._db.execute("PRAGMA trusted_schema = OFF")
            self._db.execute("PRAGMA foreign_keys = ON")
            if self._db.execute("PRAGMA foreign_keys").fetchone() != (1,):
                raise RuntimeError("SQLite foreign key enforcement is required")
            self._db.executescript(SCHEMA)
            with self._db:
                self._db.execute(
                    "INSERT INTO settings VALUES (1, ?, ?) ON CONFLICT DO NOTHING",
                    (model, dimensions),
                )
                stored = self._db.execute(
                    "SELECT model, dimensions FROM settings"
                ).fetchone()
                if stored != (model, dimensions):
                    raise ValueError("index uses a different model or vector size")
        except BaseException:
            self.close()
            raise

    @classmethod
    def open_existing(cls, path: str | PathLike, *, model: str) -> Self:
        """Open a provisioned index for querying without creating or migrating it."""
        check_id(model)
        uri = Path(path).resolve().as_uri() + "?mode=ro"
        db = sqlite3.connect(uri, uri=True, autocommit=True)
        try:
            db.execute("PRAGMA trusted_schema = OFF")
            row = db.execute("SELECT model, dimensions FROM settings WHERE singleton=1")
            settings = row.fetchone()
            if settings is None or settings[0] != model:
                raise ValueError("index uses a different embedding model")
            instance = cls.__new__(cls)
            instance._db = db
            instance._dimensions = settings[1]
            return instance
        except BaseException:
            db.close()
            raise

    def close(self) -> None:
        self._db.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()

    def put_document(
        self,
        tenant_id: str,
        document_id: str,
        chunks: Iterable[Chunk],
        *,
        policy: Policy = _NO_GRANTS,
    ) -> None:
        """Atomically replace all chunks and rules. Omitting policy removes grants."""
        key = (check_id(tenant_id), check_id(document_id))
        rows = []
        for position, chunk in enumerate(chunks):
            if not isinstance(chunk.text, str) or not chunk.text.strip():
                raise ValueError("chunk text must be nonblank")
            rows.append(
                (*key, position, chunk.text, encode(chunk.vector, self._dimensions))
            )
        if not rows:
            raise ValueError("a document needs at least one chunk")

        with self._db:
            # Cascading deletes are scoped to this exact tenant and document.
            self._db.execute(
                "DELETE FROM documents WHERE tenant_id=? AND document_id=?", key
            )
            self._db.execute("INSERT INTO documents VALUES (?, ?)", key)
            self._db.executemany("INSERT INTO chunks VALUES (?, ?, ?, ?, ?)", rows)
            self._insert_rules(key, policy)

    def set_policy(self, tenant_id: str, document_id: str, policy: Policy) -> None:
        """Replace a document's full policy without recomputing its embeddings."""
        key = (check_id(tenant_id), check_id(document_id))
        with self._db:
            self._db.execute("DELETE FROM rules WHERE tenant_id=? AND document_id=?", key)
            if not self._db.execute(
                "SELECT 1 FROM documents WHERE tenant_id=? AND document_id=?", key
            ).fetchone():
                raise KeyError(key)
            self._insert_rules(key, policy)

    def _insert_rules(self, key: tuple[str, str], policy: Policy) -> None:
        if not isinstance(policy, Policy):
            raise TypeError("expected a Policy")
        assignments = (
            ("user", "allow", policy.allow_users),
            ("group", "allow", policy.allow_groups),
            ("user", "deny", policy.deny_users),
            ("group", "deny", policy.deny_groups),
        )
        self._db.executemany(
            "INSERT INTO rules VALUES (?, ?, ?, ?, ?)",
            (
                (*key, kind, subject, effect)
                for kind, effect, subjects in assignments
                for subject in subjects
            ),
        )

    def set_groups(self, principal: Principal, group_ids: Collection[str]) -> None:
        """Replace memberships for one tenant and user. An empty set removes all."""
        groups = checked_ids(group_ids)
        params = _identity(principal)
        with self._db:
            self._db.execute(
                "DELETE FROM memberships WHERE tenant_id=:tenant AND user_id=:user", params
            )
            self._db.executemany(
                "INSERT INTO memberships VALUES (:tenant, :user, :group_id)",
                ({**params, "group_id": group} for group in groups),
            )

    def can_read(self, principal: Principal, document_id: str) -> bool:
        """Return False for both missing and unauthorized documents."""
        row = self._db.execute(
            READABLE + "SELECT 1 FROM readable WHERE document_id = :doc",
            {**_identity(principal), "doc": check_id(document_id)},
        ).fetchone()
        return row is not None

    def search(
        self, principal: Principal, vector: Iterable[float], *, k: int = 5
    ) -> list[Hit]:
        """Return up to k authorized chunks in descending cosine similarity order."""
        params = _identity(principal)
        if type(k) is not int or k < 1:
            raise ValueError("k must be a positive integer")
        query = unit_vector(vector, self._dimensions)
        # SQLite binds signed 64-bit integers. Larger limits still mean all hits.
        limit = min(k, 2**63 - 1)
        # Keep the query vector local to this search. The callback receives only
        # permitted vectors. SQLite returns text after ranking in the same snapshot.
        self._db.create_function("rag_cosine", 1, partial(cosine, query))
        try:
            with closing(self._db.execute(SEARCH, {**params, "k": limit})) as rows:
                return [Hit(*row) for row in rows]
        finally:
            self._db.create_function("rag_cosine", 1, None)
