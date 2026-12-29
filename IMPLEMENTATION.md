# Implementation log

[Original plan](PLAN.md) · [Run the experiment](README.md#run-it-yourself) · [Technical walkthrough](HOW_IT_WORKS.md)

The first version took three commits. The test counts below come from running each commit separately on Python 3.12 and 3.13.

## 1. Decide who can read a document

A direct invitation and a group restriction can apply to the same person. [The permission query](rag_access_control/_sql.py) looks up both. A document needs at least one matching grant, and any matching denial excludes it.

The [policy tests](tests/test_policy.py) try all 16 combinations of user and group grants and denies. They also replace a document without specifying a policy. The new text stays private even if the previous version had readers.

[`dbe67c5`](https://github.com/vais-hnav/rag-access-control/commit/dbe67c53d3861936b259a4afb4b1b1640dcb6961) · 10 tests passed on each Python version.

## 2. Catch a permission check that runs too late

A correct-looking result can hide a search that scored private passages. The [retrieval test](tests/test_search.py) puts ten perfect matches in a denied document, ten in a document without grants and ten in another tenant. The only permitted passage scores 0.6.

[The search](rag_access_control/index.py) returned that passage. The scorer ran once. A separate test used 24 users across three tenants and three result limits. All 72 searches agreed with an independent calculation in Python.

[`9ff28a7`](https://github.com/vais-hnav/rag-access-control/commit/9ff28a735bce1da0b55c186e45d3229eb7ffab83) · 19 tests passed on each version, including revocation through a second connection.

## 3. Ask Sam's question again

The [demo](rag_access_control/demo.py) keeps the query vector and documents in memory while Sam leaves the launch team. The first search at Oak found 14 October. The last found only the season. Jo's direct grant lost to the vendor restriction, Ari got no context and Elm's copy of the plan gave 3 March.

The [demo tests](tests/test_demo.py) check each person's output with word counts. We also ran the optional local model separately. Its 384-dimensional vectors produced the [same five outcomes](HOW_IT_WORKS.md#compare-the-two-runs).

[`314a70e`](https://github.com/vais-hnav/rag-access-control/commit/314a70ee2ff5718400c709a0a616ad6f0c9e29e1) · 21 tests passed on each version. The offline demo ran from a fresh public clone. Both demos also ran from the installed wheel.

## 4. Identify every scored passage

The original test counted calls. The [new checks](tests/test_boundaries.py) identify each vector independently, including passages that lose the ranking. The test compares the exact inputs and the final hits across all 64 rule combinations for one user and two groups.

A second connection committed a change while the first was scoring. Removing a membership, adding a denial and replacing the document all left the running search on its original snapshot. Each change took effect on the next search.

[`fc8c7cd`](https://github.com/vais-hnav/rag-access-control/commit/fc8c7cd4081e481435f5c6c31ad3fc1397bab7db) · 23 tests passed on Python 3.12 and 3.13 before the retrieval change.

## 5. Fetch the text after choosing the winners

With 100 readable passages and a limit of one, the caller saw one hit but the SQLite driver handed Python all 100 texts. The [new query](rag_access_control/_sql.py) keeps ranking and text lookup in the same statement. It calls the existing cosine function on permitted vectors, then fetches the passages that won.

The [measurement](HOW_IT_WORKS.md#how-much-text-came-back) fell from 409,600 to 4,096 bytes of returned passage text for that search. Asking for everything still returned all 100 passages. The checks rejected [four deliberately incorrect queries](HOW_IT_WORKS.md#would-a-broken-query-pass), including one that calculated the right scores and dropped the tenant check only when looking up text.

[`91b368b`](https://github.com/vais-hnav/rag-access-control/commit/91b368bd984d9ef38bac95b3d177c6a74d9b02f2) · 25 tests passed on Python 3.12 with SQLite 3.55.0 and Python 3.13 with SQLite 3.50.4. The word-count and BGE demos kept all five results.
