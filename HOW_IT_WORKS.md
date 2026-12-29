# How one search works

Jo asks for the Atlas launch date. The exact date appears in a restricted plan. A staff announcement gives only the season. Both passages are relevant, and the application asks for just one.

If retrieval chose the closest passage first, the restricted plan would take the only slot. Removing it afterward would leave Jo with no context. Instead, the index decides which passages may compete for that slot.

## 1. Establish who is asking

The host verifies Jo's identity and tenant, then constructs `Principal("oak", "jo")`. A trusted process has already called `set_groups` with Jo's current memberships. The search interface accepts a principal, a query vector and a result limit. It has no argument for a client to supply groups or override a policy.

The index treats IDs as exact, case-sensitive strings. Users and groups have distinct namespaces. A group named `jo` confers no rights on a user with that name.

## 2. Resolve the parent documents

[The SQL query](rag_access_control/_sql.py) builds three subjects for Jo, all scoped to Oak. They are the user `jo` and the groups `staff` and `vendors`.

| Document | Matching grants | Matching denies | Eligible chunks |
| --- | --- | --- | --- |
| Oak launch plan | User `jo` | Group `vendors` | None |
| Oak staff update | Group `staff` | None | One |
| Elm launch plan | Outside Jo's tenant | Outside Jo's tenant | None |

The query groups matching rules by tenant and document. A document with no match produces no group, so it remains private. For each group, an allow contributes 1 and a deny contributes 0. Only groups whose minimum is 1 survive. This gives every matching deny priority and prevents duplicate hits when several grants apply.

The final join uses **both tenant ID and document ID**. Every chunk inherits the parent's decision. The database returns only eligible rows to Python. A caller never needs to check access separately and then fetch content in a second operation.

## 3. Rank only eligible passages

[The search method](rag_access_control/index.py) normalizes the query and streams the permitted rows into an exact cosine search. Stored vectors are already normalized. A heap keeps up to `k` results. A tie goes to the earlier document ID, then the lower chunk position.

The following scores came from separate searches by authorized users in the [fictional demo](rag_access_control/demo.py). Jo's search never scores the launch plan.

| Passage | Word counts | Local BGE model |
| --- | ---: | ---: |
| Sam's launch plan at Oak | 0.802 | 0.866 |
| Jo's staff update at Oak | 0.390 | 0.856 |

Scores are rounded to three decimals and can vary by model or runtime. Each run ranks only within its own embedding space.

A `Hit` contains the document ID, zero-based position, text and score. The result limit counts chunks. Several chunks from one document can appear. A search with no accessible passages returns an empty list. A low score can still win, so applications that need an evidence threshold should check the score before sending context to a model.

## 4. Change access without re-embedding

Each search reads memberships, rules and chunks in one [SQLite statement snapshot](https://www.sqlite.org/isolation.html). Once a change commits, the next search sees it, even through another connection. An in-progress search can finish using the previous snapshot. Revocation cannot recall text already delivered to a caller.

| Operation | Effect |
| --- | --- |
| `put_document(tenant_id, document_id, chunks, policy=...)` | Atomically replaces content and rules. Omitting the policy removes all grants. |
| `set_policy(tenant_id, document_id, policy)` | Replaces the full policy for an existing document, preserving vectors. A missing document raises `KeyError`. |
| `set_groups(principal, group_ids)` | Replaces that user's memberships in that tenant. An empty set removes them all. |
| `can_read(principal, document_id)` | Returns the current decision. A missing document and a denied document both return `False`. |

A lost group membership also removes that group's denies. For example, removing Jo from `vendors` would leave the direct grant in force. Synchronize **all** current groups, including restrictive ones. If the source of membership or identity data is unavailable, stop the request instead of guessing at membership.

## Integration limits

- **Trust boundary.** Only trusted server code should construct principals, write rules or open the database. Keep tenant IDs out of model-controlled arguments. SQLite stores unencrypted passage text and vectors.
- **Embeddings.** Supply nonzero finite vectors from a consistent encoder. An index records the model label and dimension, and rejects mismatched settings on reopen. A label cannot detect a caller passing a different model's vectors of the same size.
- **Scale.** Exact search scores every permitted chunk. It suits small to moderate local collections. Use one index connection per thread. Long reads can delay writers.
- **Downstream use.** The library does not cache results. An application cache, conversation history or citation link can preserve access after revocation. Check permissions again when serving stored context. Treat retrieved text as untrusted input to the model.

For a wider checklist of ingestion, permission changes and answer caching, see the [OWASP RAG Security Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/RAG_Security_Cheat_Sheet.html).
