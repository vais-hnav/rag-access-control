"""Run one question under different permissions, using fictional documents."""

import argparse
import re
from collections import Counter
from functools import partial

from . import Chunk, Index, Policy, Principal
from ._model import ModelError, complete

QUESTION = "What is the launch date for Atlas?"
OAK_PLAN = "The launch date for Atlas is 14 October."
OAK_CHECKLIST = "Atlas launch checklist owners meet on Mondays."
OAK_STAFF = "Atlas will launch in the autumn. We will share an exact date later."
ELM_PLAN = "The launch date for Atlas is 3 March."
PASSAGES = [OAK_PLAN, OAK_CHECKLIST, OAK_STAFF, ELM_PLAN]

MODEL = "BAAI/bge-small-en-v1.5"
REVISION = "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"


def _word_counts() -> list[list[int]]:
    """One coordinate per word in this fixed example. No network or model needed."""
    counts = [
        Counter(re.findall(r"\w+", text.casefold())) for text in [QUESTION, *PASSAGES]
    ]
    words = sorted(set().union(*counts))
    return [[row[word] for word in words] for row in counts]


def _semantic_vectors() -> list[list[float]]:
    try:
        from sentence_transformers import SentenceTransformer
    except ModuleNotFoundError as exc:
        if exc.name != "sentence_transformers":
            raise
        raise SystemExit(
            'Install the model dependencies with python -m pip install ".[semantic]"'
        ) from exc

    encoder = SentenceTransformer(
        MODEL,
        revision=REVISION,
        device="cpu",
        trust_remote_code=False,
        model_kwargs={"use_safetensors": True},
    )
    query = "Represent this sentence for searching relevant passages: " + QUESTION
    return encoder.encode([query, *PASSAGES], show_progress_bar=False).tolist()


def _answer(passage: str) -> str:
    answer = complete(
        "Answer the question with only the exact date or season copied verbatim "
        "from the passage. No quotes, punctuation or explanation.\n"
        f"Question: {QUESTION}\nPassage: {passage}",
        allow_hosted=True,
    )
    # A model cannot introduce a date from a different document or an earlier request.
    if answer not in passage:
        raise ModelError("Withheld a model answer absent from the permitted passage.")
    return answer


def _show(index: Index, query, user: Principal, reason: str, *, live: bool) -> None:
    print(f"\n{user.user_id.title()} at {user.tenant_id.title()} | {reason}")
    hits = index.search(user, query, k=1)
    if not hits:
        print("  No matching context.")
        return
    hit = hits[0]
    print(f"  {hit.document_id} [{hit.position}]  cosine {hit.score:.3f}")
    print(f"  {hit.text}")
    if live:
        print(f"  Model answer | {_answer(hit.text)}")


def run(*, semantic: bool = False, live: bool = False) -> None:
    model = f"{MODEL}@{REVISION}" if semantic else "word-counts"
    query, *vectors = _semantic_vectors() if semantic else _word_counts()
    plan, checklist, staff, other = (
        Chunk(text, vector) for text, vector in zip(PASSAGES, vectors, strict=True)
    )
    sam = Principal("oak", "sam")
    jo = Principal("oak", "jo")
    print(f"{QUESTION}\n{model} | {len(query)} dimensions | top 1")
    with Index(model=model, dimensions=len(query)) as index:
        index.put_document(
            "oak",
            "launch-plan",
            [plan, checklist],
            policy=Policy(
                allow_groups={"launch"}, allow_users={"jo"}, deny_groups={"vendors"}
            ),
        )
        index.put_document(
            "oak", "staff-update", [staff], policy=Policy(allow_groups={"staff"})
        )
        index.put_document(
            "elm", "launch-plan", [other], policy=Policy(allow_users={"sam"})
        )
        index.set_groups(sam, {"staff", "launch"})
        index.set_groups(jo, {"staff", "vendors"})

        show = partial(_show, index, query, live=live)
        show(sam, "Launch team member")
        show(jo, "Vendor restriction overrides a direct grant")
        show(Principal("oak", "ari"), "No grants")
        show(Principal("elm", "sam"), "Same IDs in a different tenant")

        index.set_groups(sam, {"staff"})
        show(sam, "Launch access revoked, still on staff")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--semantic", action="store_true", help="use a local BGE sentence embedding model"
    )
    parser.add_argument(
        "--live", action="store_true", help="ask a model using each permitted passage"
    )
    args = parser.parse_args()
    try:
        run(semantic=args.semantic, live=args.live)
    except ModelError as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
