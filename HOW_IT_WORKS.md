# How RAG Access Control works

[Back to the quick start](README.md) · [Run the five searches](README.md#run-it-yourself) · [Implementation log](IMPLEMENTATION.md)

Jo asks for the Atlas launch date. The exact date appears in a restricted plan. A staff announcement gives only the season. Both passages are relevant, and the application asks for just one.

If retrieval chose the closest passage first, the restricted plan would take the only slot. Removing it afterward would leave Jo with no context. Instead, the index decides which passages may compete for that slot.

## Follow one search

The [demo](rag_access_control/demo.py) has already embedded the question. When Jo asks for one result, the application calls `index.search(jo, query, k=1)`.

```mermaid
sequenceDiagram
    participant App as Host application
    participant I as Index
    participant DB as SQLite
    participant S as Cosine scorer
    App->>I: Search as Jo at Oak for one passage
    I->>DB: Find the best readable passage for Jo at Oak
    DB->>DB: Match staff and vendor rules with the direct grant
    DB->>S: Staff update vector
    S-->>DB: 0.390 with word counts
    DB->>DB: Look up text for the winning key
    DB-->>I: Staff update, source and score
    I-->>App: Staff update and source details
```

### Who is asking?

The host verifies Jo's identity and tenant, then constructs `Principal("oak", "jo")`. A trusted process has already called `set_groups` with Jo's current memberships. The search interface accepts a principal, a query vector and a result limit. It has no argument for a client to supply groups or override a policy.

The index treats IDs as exact, case-sensitive strings. Users and groups have distinct namespaces. A group named `jo` confers no rights on a user with that name.

### Which documents can Jo read?

[The SQL query](rag_access_control/_sql.py) builds three subjects for Jo, all scoped to Oak. They are the user `jo` and the groups `staff` and `vendors`.

| Document | Matching grants | Matching denies | Eligible chunks |
| --- | --- | --- | --- |
| Oak launch plan | User `jo` | Group `vendors` | None |
| Oak staff update | Group `staff` | None | One |
| Elm launch plan | Outside Jo's tenant | Outside Jo's tenant | None |

The query groups matching rules by tenant and document. A document with no match produces no group, so it remains private. For each group, an allow contributes 1 and a deny contributes 0. Only groups whose minimum is 1 survive. This gives every matching deny priority and prevents duplicate hits when several grants apply.

The first join uses **both tenant ID and document ID** to find the chunks of readable documents. Every chunk inherits its parent's decision. The [SQLite join order](https://www.sqlite.org/optoverview.html#manual_control_of_query_plans_using_cross_join) puts the readable documents on the outside of the loop. Each one supplies a key for looking up its own vectors.

### Which passage comes back?

[The search method](rag_access_control/index.py) normalizes the query once. It registers [the Python cosine function](rag_access_control/_vectors.py) with SQLite for this search. SQLite passes each permitted vector to the function and gets a score back. The callback has no passage text argument.

The `winners` part of the query keeps up to `k` keys and scores. A tie goes to the earlier document ID, then the lower chunk position. The final join fetches text by **tenant, document and chunk position**. Dropping the tenant here could expose Elm's text even if every score was correct. The outer query repeats the sort to preserve the ranking after the join.

The library releases the callback in a `finally` block. One test makes the scorer raise a `ValueError` after a perfect first match. The caller gets `sqlite3.OperationalError`, the driver returns no partial rows and a second search with a different query succeeds.

A `Hit` contains the document ID, zero-based position, text and score. The result limit counts chunks. Several chunks from one document can appear. A search with no accessible passages returns an empty list. A low score can still win, so applications that need an evidence threshold should check the score before sending context to a model.

## Compare the two runs

Run the [offline demo](README.md#run-it-yourself) first. Then [repeat it with BGE](README.md#try-a-local-model). The first run counts how often each of 24 words occurs in the question and passages. The second uses a [fixed model revision](https://huggingface.co/BAAI/bge-small-en-v1.5/tree/5c38ec7c405ec4b44b94cc5a9bb96e735b38267a) to produce 384 numbers for each text.

The following scores came from separate searches by authorized users in the [fictional demo](rag_access_control/demo.py). Jo's search never scores the launch plan.

| Passage | Word counts | Local BGE model |
| --- | ---: | ---: |
| Sam at Oak, launch plan | 0.802 | 0.866 |
| Jo at Oak, staff update | 0.390 | 0.856 |
| Ari at Oak | No result | No result |
| Sam at Elm, launch plan | 0.802 | 0.865 |
| Sam at Oak after revocation, staff update | 0.390 | 0.856 |

Scores are rounded to three decimals and can vary by model or runtime. Each run ranks only within its own embedding space.

## Check the evidence

The labels beside each person's name come from the demo script. The [retrieval checks](tests/test_boundaries.py) observe what actually crossed two boundaries during a search. Run them from the repository root.

```sh
python3 -m unittest -v tests.test_boundaries
```

### Which vectors reached the scorer?

Counting calls alone can miss a swap. One forbidden vector could replace one allowed vector and leave the count unchanged. The test gives every chunk a different vector of the form `[tag, 1]`. Dividing the first coordinate by the second recovers the tag even after normalization.

The fixture tries all 64 ways to grant or deny access to one user and two groups. One group shares the user's name. Two tenants reuse the same 64 document IDs. Every document has two chunks with opposite tags. The query `[0, 1]` gives those chunks equal scores, so a tie at the cutoff tests which position survives.

For four membership states and three result limits, a separate calculation uses the original six rule bits to list the expected tags. The test compares those tags with **every scorer input**, including duplicates. It also checks the returned IDs, positions, text and scores against a full sort. It never asks `can_read` for the expected answer.

### How much text came back?

A second fixture gives Sam 100 readable passages and 30 forbidden perfect matches. Each passage contains 4,096 ASCII bytes. A [Python row factory](https://docs.python.org/3/library/sqlite3.html#how-to-create-and-use-row-factories) observes the result rows before the library builds any hits. A trace callback counts statements.

| Requested hits | Text returned by the [original search](https://github.com/vais-hnav/rag-access-control/blob/fc8c7cd4081e481435f5c6c31ad3fc1397bab7db/rag_access_control/index.py) | Text returned by the [revised query](rag_access_control/_sql.py) |
| ---: | ---: | ---: |
| 1 | 409,600 bytes | 4,096 bytes |
| 5 | 409,600 bytes | 20,480 bytes |
| 1,000 | 409,600 bytes | 409,600 bytes |

Both versions scored the same 100 permitted vectors. The old query returned their text to Python for ranking, even when the caller needed one passage. The new query returns the winning text in one statement. These counts cover passage text in result rows. They say nothing about disk reads, process memory, timing or the confidentiality of the underlying SQLite file.

### Would a broken query pass?

Run this example in Python from the checkout. It changes one part of the search at a time in memory and runs the same test. A SQL error would invalidate the experiment, so the example requires an assertion failure for each change.

```python
from unittest import TestResult
from unittest.mock import patch

from rag_access_control._sql import SEARCH
from tests.test_boundaries import RetrievalBoundaryTest

changes = [
    ("MIN(CASE", "MAX(CASE"),
    ("USING (tenant_id, document_id)", "USING (document_id)"),
    ("USING (tenant_id, document_id, position)", "USING (document_id, position)"),
    (
        "ORDER BY score DESC, c.document_id, c.position",
        "ORDER BY score DESC, c.document_id, c.position DESC",
    ),
]

for old, new in changes:
    assert SEARCH.count(old) == 1
    result = TestResult()
    test = RetrievalBoundaryTest(
        "test_exact_candidates_for_every_rule_and_membership_combination"
    )
    with patch("rag_access_control.index.SEARCH", SEARCH.replace(old, new)):
        test.run(result)
    assert result.failures and not result.errors, result.errors
    print(new, len(result.failures), "failed comparisons")
```

Letting a grant override a deny failed all 12 comparisons. Dropping tenant scope from either join also failed all 12. Reversing the chunk tie-break failed eight. The four searches that asked for every chunk still passed because the outer sort restored the order after selection.

## Change one membership

Try this in Python from the repository root. The example uses two small vectors and a temporary in-memory database. It keeps Jo's direct grant in place and changes only the vendor membership.

```python
from rag_access_control import Chunk, Index, Policy, Principal

jo = Principal("oak", "jo")
with Index(model="example", dimensions=2) as index:
    index.put_document(
        "oak",
        "launch-plan",
        [Chunk("14 October", [1, 0])],
        policy=Policy(allow_users={"jo"}, deny_groups={"vendors"}),
    )
    index.put_document(
        "oak",
        "staff-update",
        [Chunk("Autumn", [3, 4])],
        policy=Policy(allow_groups={"staff"}),
    )
    index.set_groups(jo, {"staff", "vendors"})
    print(index.search(jo, [1, 0], k=1)[0].text)

    index.set_groups(jo, {"staff"})
    print(index.search(jo, [1, 0], k=1)[0].text)
```

The first search prints `Autumn`. The second prints `14 October`. Removing a group can give someone access when that group was the reason for a denial.

### When does the change take effect?

Each search reads memberships, rules and chunks in one [SQLite statement snapshot](https://www.sqlite.org/isolation.html). Once a change commits, the next search sees it, even through another connection. An in-progress search can finish using the previous snapshot. Revocation cannot recall text already delivered to a caller.

The [overlapping write test](tests/test_boundaries.py) enables write-ahead logging on a temporary database. During the first score, a second connection commits a membership removal, a new denial or a private replacement of the plan. Each case starts fresh. The running search returns the original date and the staff update. The next search returns just the update. The replacement's private text must appear in neither result. Triggering the write inside the scorer fixes the order of events without a timer.

| Operation | Effect |
| --- | --- |
| `put_document(tenant_id, document_id, chunks, policy=...)` | Atomically replaces content and rules. Omitting the policy removes all grants. |
| `set_policy(tenant_id, document_id, policy)` | Replaces the full policy for an existing document, preserving vectors. A missing document raises `KeyError`. |
| `set_groups(principal, group_ids)` | Replaces that user's memberships in that tenant. An empty set removes them all. |
| `can_read(principal, document_id)` | Returns the current decision. A missing document and a denied document both return `False`. |

Synchronize **all** current groups, including restrictive ones. If the source of membership or identity data is unavailable, stop the request instead of guessing at membership.

## Use your own documents

Install the library from the repository root in a virtual environment with `python3 -m pip install .`. Split each document into passages and embed them with your encoder. Supply each passage as a `Chunk` and attach the policy once to its parent document.

Here is a complete example using two stand-in vectors. Replace them and the query vector with your encoder's output. The host should get Mia's identity from the authenticated session.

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
    context = [hit.text for hit in hits]
    assert context == ["Pay schedule"]

    index.set_groups(mia, {"contractors"})
    assert index.search(mia, [1, 0], k=1) == []
```

Pass only the returned text to your answer generator. Keep each hit's `document_id` and `position` for citations. If the list is empty, the search found no permitted evidence.

To keep the index between runs, pass a file path as the first argument, for example `Index("knowledge.sqlite", model="example", dimensions=2)`. Use the same model label and dimensions when reopening it. Run the writes during ingestion or permission updates. A normal search only needs the verified principal, query vector and result limit.

## Where the boundary ends

- **Trust boundary.** Only trusted server code should construct principals, write rules or open the database. Keep tenant IDs out of model-controlled arguments. SQLite stores unencrypted passage text and vectors.
- **Embeddings.** Supply nonzero finite vectors from a consistent encoder. An index records the model label and dimension, and rejects mismatched settings on reopen. A label cannot detect a caller passing a different model's vectors of the same size.
- **Scale.** Exact search scores every permitted chunk. It suits small to moderate local collections. Use one index connection per thread. Long reads can delay writers.
- **Downstream use.** The library does not cache results. An application cache, conversation history or citation link can preserve access after revocation. Check permissions again when serving stored context. Treat retrieved text as untrusted input to the model.

For a wider checklist of ingestion, permission changes and answer caching, see the [OWASP RAG Security Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/RAG_Security_Cheat_Sheet.html).

## Reproduce the checks

```sh
python3 -m unittest discover -v
python3 -m rag_access_control.demo
```

The [policy tests](tests/test_policy.py) exercise conflicting rules and failed writes. The [search tests](tests/test_search.py) check ranking, tenant isolation and changes made through a separate connection. The [demo tests](tests/test_demo.py) verify the five offline results. Run the [semantic demo](README.md#try-a-local-model) separately to check the local model.
