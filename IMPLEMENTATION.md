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
