# RAG Access Control

Enforce document permissions before ranking passages for retrieval-augmented generation (RAG).

A direct grant can conflict with a group restriction. For example, a consultant might be invited to a project while a company rule excludes contractors from payroll documents. A matching deny always wins, even if the user has a direct grant.

## Try a search

```python
from rag_access_control import Chunk, Index, Policy, Principal

mia = Principal("oak", "mia")
with Index(model="example", dimensions=2) as index:
    index.set_groups(mia, {"staff", "contractors"})
    index.put_document(
        "oak",
        "payroll",
        [Chunk("Salary adjustments", [1, 0])],
        policy=Policy(allow_users={"mia"}, deny_groups={"contractors"}),
    )
    index.put_document(
        "oak",
        "handbook",
        [Chunk("Pay schedule", [3, 4])],
        policy=Policy(allow_groups={"staff"}),
    )
    hits = index.search(mia, [1, 0], k=1)
    assert [hit.text for hit in hits] == ["Pay schedule"]
    index.set_groups(mia, {"contractors"})
    assert index.search(mia, [1, 0], k=1) == []
```

The payroll passage is a perfect vector match. SQLite excludes it before scoring, so it cannot take the only available slot. Each search reads the current rules and group memberships in a single statement. The next search sees committed changes without reindexing.

## Policy and storage

The host application authenticates a user and selects their tenant. Each tenant has its own documents, groups and memberships. The index stores a single policy per document in SQLite. Every chunk inherits that policy.

- A document starts private. At least one user or group grant must match.
- A matching user or group deny blocks the entire document.
- Replacing the document replaces its grants and denies in the same transaction. Use `set_policy` to change access without replacing chunks.
- `set_groups` replaces one user's memberships in one tenant. Only a trusted administrator or sync process should call it.

Requires Python 3.12 or newer. Run `python3 -m unittest discover -v` from the repository root.

The library accepts embeddings from any model. Use the same model and dimension for every document and query in an index. Search returns up to `k` chunks ranked by cosine similarity, breaking ties by document ID and then zero-based chunk position.
