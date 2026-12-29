# RAG Access Control

Enforce document permissions before ranking passages for retrieval-augmented generation (RAG).

A direct grant can conflict with a group restriction. For example, a consultant might be invited to a project while a company rule excludes contractors from payroll documents. A matching deny always wins, even if the user has a direct grant.

## Policy and storage

The host application authenticates a user and selects their tenant. Each tenant has its own documents, groups and memberships. The index stores a single policy per document in SQLite. Every chunk inherits that policy.

- A document starts private. At least one user or group grant must match.
- A matching user or group deny blocks the entire document.
- Replacing the document replaces its grants and denies in the same transaction. Use `set_policy` to change access without replacing chunks.
- `set_groups` replaces one user's memberships in one tenant. Only a trusted administrator or sync process should call it.

Requires Python 3.12 or newer. Run `python3 -m unittest discover -v` from the repository root.

The first phase covers storage and permission checks. Ranked retrieval and a fictional example follow in the next two phases.
