"""Observe the actual scorer inputs and the snapshot used by each search."""

import itertools
import math
import sqlite3
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from rag_access_control import Chunk, Index, Policy, Principal
from rag_access_control._vectors import cosine

SAM = Principal("oak", "sam")


class RetrievalBoundaryTest(unittest.TestCase):
    def test_scoring_error_returns_no_partial_rows_and_next_search_is_fresh(self):
        db = self.enterContext(Index(model="pairs", dimensions=2))
        db.put_document(
            "oak",
            "plan",
            [Chunk("Launch", [1, 0]), Chunk("Checklist", [0, 1])],
            policy=Policy(allow_users={"sam"}),
        )
        returned = []

        def capture(cursor, row):
            returned.append(row)
            return row

        db._db.row_factory = capture
        # Fail after a perfect match. Even k=1 must finish evaluating candidates.
        with patch("rag_access_control.index.cosine", side_effect=[1.0, ValueError()]):
            with self.assertRaises(sqlite3.OperationalError):
                db.search(SAM, [1, 0], k=1)
        self.assertEqual(returned, [])
        self.assertEqual(db.search(SAM, [0, 1], k=1)[0].text, "Checklist")

    def test_only_winning_passages_cross_the_sqlite_result_boundary(self):
        db = self.enterContext(Index(model="pairs", dimensions=2))
        grant = Policy(allow_users={"sam"})
        db.set_groups(SAM, {"vendors"})
        texts = [f"passage-{i}".ljust(4096, ".") for i in range(100)]
        db.put_document(
            "oak", "plan", [Chunk(t, [i + 1, 1]) for i, t in enumerate(texts)], policy=grant
        )
        # All 30 excluded vectors would beat the best eligible match.
        blocked = [Chunk(f"blocked-{i}".ljust(4096, "."), [1, 0]) for i in range(10)]
        conflict = Policy(allow_users={"sam"}, deny_groups={"vendors"})
        db.put_document("oak", "denied", blocked, policy=conflict)
        db.put_document("oak", "private", blocked)
        db.put_document("elm", "plan", blocked, policy=grant)

        passages = []
        statements = []

        def observe(cursor, row):
            # Inspect every returned value, even rows later discarded by Python.
            passages.extend(v for v in row if isinstance(v, str) and len(v) == 4096)
            return row

        db._db.row_factory = observe
        db._db.set_trace_callback(statements.append)
        for k in (1, 5, 1000, 2**64):
            with self.subTest(k=k):
                passages.clear()
                statements.clear()
                with patch("rag_access_control.index.cosine", wraps=cosine) as score:
                    hits = db.search(SAM, [1, 0], k=k)
                expected = texts[::-1][:k]
                self.assertEqual(len(statements), 1)
                self.assertEqual(score.call_count, 100)
                self.assertEqual([hit.text for hit in hits], expected)
                self.assertEqual(len(passages), len(expected))
                self.assertCountEqual(passages, expected)

    def test_exact_candidates_for_every_rule_and_membership_combination(self):
        db = self.enterContext(Index(model="pairs", dimensions=2))
        # One user and two groups, each independently granted and/or denied.
        # The first group deliberately shares the user's name.
        groups = ("sam", "vendors")
        rules = list(itertools.product((False, True), repeat=6))
        for i, (user, a, b, block, x, y) in enumerate(rules):
            policy = Policy(
                allow_users={"sam"} if user else set(),
                deny_users={"sam"} if block else set(),
                allow_groups=set(itertools.compress(groups, (a, b))),
                deny_groups=set(itertools.compress(groups, (x, y))),
            )
            for tenant, offset in (("oak", 1), ("elm", 65)):
                # x/y survives normalization and identifies both tenant and position.
                tag = i + offset
                db.put_document(
                    tenant,
                    str(i),
                    [Chunk(str(tag), [tag, 1]), Chunk(str(-tag), [-tag, 1])],
                    policy=policy,
                )

        for in_a, in_b in itertools.product((False, True), repeat=2):
            db.set_groups(SAM, set(itertools.compress(groups, (in_a, in_b))))
            # Work directly from the six input bits, without reading the stored
            # rules, invoking can_read, or using the production ranking code.
            allowed = []
            for i, (user, a, b, block, x, y) in enumerate(rules):
                if block or (in_a and x) or (in_b and y):
                    continue
                if user or (in_a and a) or (in_b and b):
                    allowed.extend((i + 1, -(i + 1)))

            # For query [0, 1], opposite signs tie and smaller magnitudes win.
            ranked = sorted(allowed, key=lambda tag: (abs(tag), tag < 0))
            for k in (1, 5, 256):
                with self.subTest(in_a=in_a, in_b=in_b, k=k):
                    with patch("rag_access_control.index.cosine", wraps=cosine) as score:
                        hits = db.search(SAM, [0, 1], k=k)
                    seen = []
                    for call in score.call_args_list:
                        vx, vy = struct.unpack("<2d", call.args[1])
                        seen.append(round(vx / vy))
                    self.assertCountEqual(seen, allowed)
                    self.assertEqual([hit.text for hit in hits], list(map(str, ranked[:k])))
                    for hit, tag in zip(hits, ranked[:k], strict=True):
                        self.assertEqual(hit.document_id, str(abs(tag) - 1))
                        self.assertEqual(hit.position, int(tag < 0))
                        self.assertAlmostEqual(hit.score, 1 / math.sqrt(1 + tag * tag))

    def test_write_during_scoring_cannot_mix_snapshots(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        path = Path(directory) / "overlap.sqlite"
        writer = self.enterContext(Index(path, model="pairs", dimensions=2))
        # WAL lets a separate connection commit while the reader is still active.
        mode = writer._db.execute("PRAGMA journal_mode = WAL").fetchone()
        self.assertEqual(mode, ("wal",))
        reader = self.enterContext(Index(path, model="pairs", dimensions=2))
        writer.put_document(
            "oak", "news", [Chunk("Autumn", [0, 1])], policy=Policy(allow_users={"sam"})
        )

        def replace():
            writer.put_document("oak", "plan", [Chunk("New private date", [1, 0])])

        def deny():
            writer.set_policy(
                "oak", "plan", Policy(allow_groups={"team"}, deny_users={"sam"})
            )

        def revoke():
            writer.set_groups(SAM, set())

        for change in (revoke, deny, replace):
            with self.subTest(change=change.__name__):
                writer.set_groups(SAM, {"team"})
                writer.put_document(
                    "oak",
                    "plan",
                    [Chunk("14 October", [1, 0])],
                    policy=Policy(allow_groups={"team"}),
                )
                committed = False

                def during_read(query, stored, change=change):
                    nonlocal committed
                    if not committed:
                        change()
                        committed = True
                    return cosine(query, stored)

                with patch("rag_access_control.index.cosine", side_effect=during_read):
                    before = reader.search(SAM, [1, 0])
                self.assertTrue(committed)
                self.assertFalse(writer._db.in_transaction)
                self.assertEqual([h.text for h in before], ["14 October", "Autumn"])
                after = reader.search(SAM, [1, 0])
                self.assertEqual([h.text for h in after], ["Autumn"])
