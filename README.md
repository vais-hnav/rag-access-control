# RAG Access Control

A Python library that checks document permissions **before ranking chunks** for retrieval-augmented generation (RAG). Bring your own embeddings. SQLite handles the rules and storage.

## What is the launch date for Atlas?

Five searches use the same question and the same index. Each asks for one passage. All documents and people in this demo are fictional.

| Who asks | What the retriever returns | Why |
| --- | --- | --- |
| Sam at Oak | 14 October | The launch team can read the plan. |
| Jo at Oak | Autumn, no exact date | A vendor restriction overrides Jo's direct grant. The staff update is still available. |
| Ari at Oak | No context | No grants match. |
| Sam at Elm | 3 March | Elm has a different plan under the same document ID. |
| Sam at Oak, after revocation | Autumn, no exact date | Sam left the launch team but still has staff access. |

With Python 3.12 or newer, run the demo from a fresh checkout. The default uses word counts, needs no dependencies and runs offline.

```sh
git clone https://github.com/vais-hnav/rag-access-control.git
cd rag-access-control
python3 -m rag_access_control.demo
```

[Follow one search through the SQL and scorer](HOW_IT_WORKS.md) · [See the retrieval tests](tests/test_search.py)

## Use it in a RAG pipeline

Install the package from the checkout with `python3 -m pip install .` in your virtual environment. Authenticate the user in your application, embed the question, and pass only the returned passages to the model. The two-dimensional vectors here make the ranking easy to check by hand.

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

The payroll passage is a perfect vector match. SQLite excludes it before scoring, so it cannot take the only available slot. Each search reads the current rules and group memberships in a single statement. The next search sees committed changes without reindexing.

## Run with semantic embeddings

This version uses [BGE small English v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5) on the CPU. The first run downloads model weights unless they're already cached. Inference runs locally. No API key is needed.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install ".[semantic]"
python -m rag_access_control.demo --semantic
```

## Where permissions apply

The host application authenticates a user and selects their tenant. Each tenant has its own documents, groups and memberships. The index stores a single policy per document in SQLite. Every chunk inherits that policy.

- A document starts private. At least one user or group grant must match.
- A matching user or group deny blocks the entire document.
- Replacing the document replaces its grants and denies in the same transaction. Use `set_policy` to change access without replacing chunks.
- `set_groups` replaces one user's memberships in one tenant. Only a trusted administrator or sync process should call it.

Use `Index("knowledge.sqlite", model="my-encoder-v1", dimensions=384)` for a file-backed index. Keep the database and write operations private to the host. Anyone with direct file access can read the documents. The library provides retrieval only. Authentication, embedding your own data and answer generation stay in your application.

## Verify the behavior

```sh
python3 -m unittest discover -v
```

The suite checks all 16 combinations of direct and inherited grants and denies. It also counts calls to the scorer, checks revocation across separate connections, and compares ranked results with a second implementation of the permission rules.
