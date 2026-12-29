import itertools
import tempfile
import unittest
from pathlib import Path

from rag_access_control import Chunk, Index, Policy, Principal

ALICE = Principal("north", "alice")
PASSAGES = [Chunk("Planning notes", [1, 0])]
GRANT = Policy(allow_users={"alice"})


class PolicyTest(unittest.TestCase):
    def setUp(self):
        self.db = self.enterContext(Index(model="test", dimensions=2))

    def put(self, policy=GRANT):
        self.db.put_document("north", "plan", PASSAGES, policy=policy)

    def test_all_direct_and_inherited_rule_combinations(self):
        self.db.set_groups(ALICE, {"engineering", "contractors"})
        for user, group, block_user, block_group in itertools.product(
            (False, True), repeat=4
        ):
            policy = Policy(
                allow_users={"alice"} if user else {"ben"},
                allow_groups={"engineering"} if group else {"support"},
                deny_users={"alice"} if block_user else {"ben"},
                deny_groups={"contractors"} if block_group else {"support"},
            )
            with self.subTest(policy=policy):
                self.put(policy)
                expected = (user or group) and not (block_user or block_group)
                self.assertEqual(self.db.can_read(ALICE, "plan"), expected)

    def test_missing_and_private_documents_look_alike(self):
        self.assertFalse(self.db.can_read(ALICE, "plan"))
        self.db.put_document("north", "plan", PASSAGES)
        self.assertFalse(self.db.can_read(ALICE, "plan"))
        with self.assertRaises(KeyError):
            self.db.set_policy("north", "missing", GRANT)

    def test_group_and_user_names_do_not_collide(self):
        self.put(Policy(allow_groups={"alice"}))
        self.assertFalse(self.db.can_read(ALICE, "plan"))
        self.db.set_groups(ALICE, {"alice"})
        self.assertTrue(self.db.can_read(ALICE, "plan"))

    def test_tenant_scopes_documents_groups_and_updates(self):
        south = Principal("south", "alice")
        team = Policy(allow_groups={"team"})
        self.put(team)
        self.db.put_document("south", "plan", PASSAGES, policy=team)
        self.db.set_groups(south, {"team"})
        self.assertFalse(self.db.can_read(ALICE, "plan"))
        self.assertTrue(self.db.can_read(south, "plan"))
        self.db.set_policy("north", "plan", GRANT)
        self.db.set_groups(south, set())
        self.assertTrue(self.db.can_read(ALICE, "plan"))
        self.assertFalse(self.db.can_read(south, "plan"))

    def test_user_group_and_document_ids_are_literal(self):
        self.put()
        self.assertFalse(self.db.can_read(Principal("north", "Alice"), "plan"))
        self.assertFalse(self.db.can_read(Principal("north", "alice "), "plan"))
        self.assertFalse(self.db.can_read(ALICE, "plan' OR 1=1 --"))
        self.assertFalse(self.db.can_read(Principal("north", "*"), "plan"))

    def test_replacing_content_does_not_inherit_grants(self):
        self.put()
        self.db.put_document("north", "plan", [Chunk("New plan", [1, 1])])
        self.assertFalse(self.db.can_read(ALICE, "plan"))

    def test_failed_writes_roll_back_the_previous_policy(self):
        self.put()
        with self.assertRaises(TypeError):
            self.db.set_policy("north", "plan", None)
        self.assertTrue(self.db.can_read(ALICE, "plan"))
        with self.assertRaises(TypeError):
            self.put(policy=None)
        self.assertTrue(self.db.can_read(ALICE, "plan"))

    def test_reject_ambiguous_values_and_freeze_inputs(self):
        with self.assertRaises(TypeError):
            Policy(allow_users="alice")
        with self.assertRaises(TypeError):
            self.db.set_groups(ALICE, "team")
        for value in ("", " ", None, 1, "x\0y"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                Principal(value, "alice")
            with self.assertRaises(ValueError):
                Policy(deny_groups={value})
        users = {"ben"}
        policy = Policy(allow_users=users)
        users.add("alice")
        self.put(policy)
        self.assertFalse(self.db.can_read(ALICE, "plan"))

    def test_reject_invalid_documents_and_vectors(self):
        for chunks in (
            [],
            [Chunk(" ", [1, 0])],
            [Chunk("new", [0, 0])],
            [Chunk("new", [1])],
            [Chunk("new", [float("inf"), 0])],
            [Chunk("new", [0, float("nan")])],
        ):
            with self.subTest(chunks=chunks), self.assertRaises(ValueError):
                self.db.put_document("north", "plan", chunks, policy=GRANT)
            self.assertFalse(self.db.can_read(ALICE, "plan"))

    def test_file_reopen_preserves_policy_and_embedding_space(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        path = Path(directory) / "index.sqlite"
        with Index(path, model="a", dimensions=2) as db:
            db.put_document("north", "plan", PASSAGES, policy=GRANT)
        with Index(path, model="a", dimensions=2) as db:
            self.assertTrue(db.can_read(ALICE, "plan"))
        for model, dimensions in (("b", 2), ("a", 3)):
            with self.assertRaises(ValueError):
                Index(path, model=model, dimensions=dimensions)
