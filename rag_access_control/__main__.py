"""Answer a question using an existing permission-filtered index."""

import argparse
import json
import sqlite3
import sys
from dataclasses import asdict

from . import Index, ModelError, Principal, answer


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--index", required=True, help="existing SQLite index")
    parser.add_argument("--encoder", required=True, help="embedding model ID of the index")
    parser.add_argument("--tenant", required=True)
    parser.add_argument(
        "--user", required=True, help="authenticated user from the trusted host"
    )
    parser.add_argument("--limit", type=int, default=3)
    parser.add_argument(
        "--allow-hosted", action="store_true", help="send question and permitted passages"
    )
    args = parser.parse_args(argv)
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict) or set(payload) != {"question", "vector"}:
            raise ValueError
        if not isinstance(payload["vector"], list):
            raise ValueError
        with Index.open_existing(args.index, model=args.encoder) as index:
            result = answer(
                index,
                Principal(args.tenant, args.user),
                payload["question"],
                payload["vector"],
                k=args.limit,
                allow_hosted=args.allow_hosted,
            )
    except ModelError as error:
        parser.exit(1, f"{error}\n")
    except (ValueError, TypeError, RecursionError, OverflowError, sqlite3.Error, OSError):
        parser.error("Check index, encoder, identity and stdin JSON (question and vector).")
    print(json.dumps({"answer": asdict(result) if result else None}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
