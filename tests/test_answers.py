import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from rag_access_control import Chunk, Index, ModelError, Policy, Principal, answer


class Answers(unittest.TestCase):
    def setUp(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "index.sqlite"
        self.writer = self.enterContext(Index(path, model="vectors", dimensions=2))
        self.who = Principal("shop", "user")
        for tenant, doc, text, recipient in [
            ("shop", "open", "Returns within 30 days", "user"),
            ("shop", "secret", "private override", "admin"),
            ("other", "open", "other tenant", "user"),
        ]:
            self.writer.put_document(
                tenant, doc, [Chunk(text, [1, 0])], policy=Policy(allow_users={recipient})
            )
        self.reader = self.enterContext(Index.open_existing(path, model="vectors"))
        self.ask = self.enterContext(patch("rag_access_control.answers.complete"))
        self.ask.return_value = '[0, "30 days"]'

    def test_exact_citation_and_no_identity_or_forbidden_passage(self):
        result = answer(self.reader, self.who, "Return window?", [1, 0], allow_hosted=True)
        self.assertEqual(
            (result.text, result.document_id, result.position), ("30 days", "open", 0)
        )
        prompt = self.ask.call_args.args[0]
        for field in ("private override", "other tenant", "shop", "user"):
            self.assertNotIn(field, prompt)
        self.assertTrue(self.ask.call_args.kwargs["allow_hosted"])

    def test_no_access_makes_no_call(self):
        self.assertIsNone(answer(self.reader, Principal("shop", "nobody"), "?", [1, 0]))
        self.ask.assert_not_called()

    def test_revocation_during_call_withholds_result(self):
        def revoke(*args, **kwargs):
            self.writer.set_policy("shop", "open", Policy())
            return '[0, "30 days"]'

        self.ask.side_effect = revoke
        with self.assertRaisesRegex(ModelError, "changed"):
            answer(self.reader, self.who, "?", [1, 0])

    def test_refusal_and_invalid_citations(self):
        self.ask.return_value = "[]"
        self.assertIsNone(answer(self.reader, self.who, "?", [1, 0]))
        for reply in ('[-1, "30 days"]', '[false, "30 days"]', '[0, "90 days"]', "{}"):
            self.ask.return_value = reply
            with self.assertRaises(ModelError):
                answer(self.reader, self.who, "?", [1, 0])
