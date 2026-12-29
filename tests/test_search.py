import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from rag_access_control import Chunk, Hit, Index, Policy, Principal
from rag_access_control._vectors import cosine

MIA = Principal("oak", "mia")
GRANT = Policy(allow_users={"mia"})


class SearchTest(unittest.TestCase):
    def setUp(self):
        self.db = self.enterContext(Index(model="pairs", dimensions=2))

    def test_stronger_forbidden_matches_never_reach_the_scorer(self):
        self.db.set_groups(MIA, {"external"})
        deny = Policy(allow_users={"mia"}, deny_groups={"external"})
        blocked = [Chunk(f"Restricted {i}", [1, 0]) for i in range(10)]
        self.db.put_document("oak", "restricted", blocked, policy=deny)
        self.db.put_document("oak", "private", blocked)
        self.db.put_document("elm", "shared", blocked, policy=GRANT)
        self.db.put_document("oak", "shared", [Chunk("Safe", [3, 4])], policy=GRANT)

        with patch("rag_access_control.index.cosine", wraps=cosine) as score:
            hits = self.db.search(MIA, [1, 0], k=1)
        score.assert_called_once()
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].document_id, "shared")
        self.assertEqual(hits[0].text, "Safe")
        self.assertAlmostEqual(hits[0].score, 0.6)

    def test_no_grants_no_results_and_no_scoring(self):
        self.db.put_document("oak", "draft", [Chunk("Hidden", [1, 0])])
        with patch("rag_access_control.index.cosine") as score:
            self.assertEqual(self.db.search(MIA, [1, 0]), [])
        score.assert_not_called()

    def test_all_chunks_inherit_policy_and_multiple_grants_do_not_duplicate_hits(self):
        self.db.set_groups(MIA, {"a", "b"})
        policy = Policy(allow_users={"mia"}, allow_groups={"a", "b"})
        chunks = [Chunk("First", [1, 0]), Chunk("Second", [0, 1])]
        self.db.put_document("oak", "brief", chunks, policy=policy)
        self.assertEqual(
            self.db.search(MIA, [0, 9]),
            [Hit("brief", 1, "Second", 1.0), Hit("brief", 0, "First", 0.0)],
        )
        self.db.set_policy("oak", "brief", Policy(allow_groups={"a"}, deny_users={"mia"}))
        self.assertEqual(self.db.search(MIA, [0, 9]), [])

    def test_stable_ties_and_negative_scores(self):
        for doc in ("z", "a"):
            self.db.put_document(
                "oak", doc, [Chunk("x", [-2, 0]), Chunk("y", [-1, 0])], policy=GRANT
            )
        self.assertEqual(
            self.db.search(MIA, [2, 0], k=3),
            [Hit("a", 0, "x", -1.0), Hit("a", 1, "y", -1.0), Hit("z", 0, "x", -1.0)],
        )

    def test_revocation_on_another_connection_affects_next_query(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        path = Path(directory) / "db.sqlite"
        writer = self.enterContext(Index(path, model="pairs", dimensions=2))
        reader = self.enterContext(Index(path, model="pairs", dimensions=2))
        writer.put_document(
            "oak",
            "board",
            [Chunk("Minutes", [1, 0])],
            policy=Policy(allow_groups={"board"}),
        )
        writer.set_groups(MIA, {"board"})
        self.assertEqual(len(reader.search(MIA, [1, 0])), 1)
        writer.set_groups(MIA, set())
        self.assertEqual(reader.search(MIA, [1, 0]), [])
        writer.set_policy("oak", "board", GRANT)
        self.assertEqual(len(reader.search(MIA, [1, 0])), 1)
        writer.set_policy("oak", "board", Policy())
        self.assertEqual(reader.search(MIA, [1, 0]), [])

    def test_failed_replacement_preserves_original_content_and_rules(self):
        self.db.put_document("oak", "guide", [Chunk("Original", [1, 0])], policy=GRANT)
        with self.assertRaises(TypeError):
            self.db.put_document(
                "oak", "guide", [Chunk("Replacement", [0, 1])], policy=None
            )
        self.assertEqual(self.db.search(MIA, [1, 0]), [Hit("guide", 0, "Original", 1.0)])

    def test_reject_invalid_query_identity_limit_and_vectors(self):
        with self.assertRaises(TypeError):
            self.db.search(None, [1, 0])
        for k in (0, -1, True, 2.5):
            with self.subTest(k=k), self.assertRaises(ValueError):
                self.db.search(MIA, [1, 0], k=k)
        for vector in ([0], [0, 0], [0, float("inf")], [float("nan"), 1]):
            with self.subTest(vector=vector), self.assertRaises(ValueError):
                self.db.search(MIA, vector)

    def test_extreme_magnitudes_preserve_cosine(self):
        self.db.put_document("oak", "tiny", [Chunk("Tiny", [5e-324, 5e-324])], policy=GRANT)
        (hit,) = self.db.search(MIA, [1.7e308, 1.7e308])
        self.assertAlmostEqual(hit.score, 1.0)

    def test_rankings_match_an_independent_permission_oracle(self):
        rng = random.Random(100)
        users = [f"u{i}" for i in range(8)]
        groups = [f"g{i}" for i in range(6)]
        tenants = ("oak", "elm", "ash")
        memberships = {}
        documents = {}
        for tenant in tenants:
            for user in users:
                principal = Principal(tenant, user)
                memberships[principal] = set(rng.sample(groups, 2))
                self.db.set_groups(principal, memberships[principal])
            for i in range(30):
                policy = Policy(
                    allow_users=rng.sample(users, 2),
                    allow_groups=rng.sample(groups, 2),
                    deny_users=rng.sample(users, 1),
                    deny_groups=rng.sample(groups, 1),
                )
                doc = f"doc{i}"
                text = f"{tenant} / {doc}"
                # Cosine against [1, 0] increases strictly with x for [x, 1].
                x = rng.random()
                documents[tenant, doc] = policy, text, x
                self.db.put_document(tenant, doc, [Chunk(text, [x, 1])], policy=policy)

        for principal, groups_for_user in memberships.items():
            allowed = []
            for (tenant, _), (policy, text, x) in documents.items():
                if tenant != principal.tenant_id:
                    continue
                user = principal.user_id
                if user in policy.deny_users or groups_for_user & policy.deny_groups:
                    continue
                if user in policy.allow_users or groups_for_user & policy.allow_groups:
                    allowed.append((x, text))
            expected = [text for _, text in sorted(allowed, reverse=True)]
            for k in (1, 5, 50):
                with self.subTest(principal=principal, k=k):
                    actual = self.db.search(principal, [1, 0], k=k)
                    self.assertEqual([hit.text for hit in actual], expected[:k])
