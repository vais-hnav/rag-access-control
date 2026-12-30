import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from rag_access_control import demo


class DemoTest(unittest.TestCase):
    def test_only_one_permitted_passage_per_request_including_after_revocation(self):
        replies = ["14 October", "autumn", "3 March", "autumn"]
        allowed = [demo.OAK_PLAN, demo.OAK_STAFF, demo.ELM_PLAN, demo.OAK_STAFF]
        with (
            patch.object(demo, "complete", side_effect=replies) as ask,
            redirect_stdout(io.StringIO()) as output,
        ):
            demo.run(live=True)
        for call, passage in zip(ask.call_args_list, allowed, strict=True):
            prompt = call.args[0]
            self.assertIn(demo.QUESTION, prompt)
            self.assertEqual(prompt.split("Passage: ")[1], passage)
            for other in set(demo.PASSAGES) - {passage}:
                self.assertNotIn(other, prompt)
        self.assertEqual(output.getvalue().count("Model answer |"), 4)
        self.assertIn("No matching context.", output.getvalue())

    def test_unsupported_answer_is_withheld(self):
        with patch.object(demo, "complete", return_value="14 October"):
            with self.assertRaises(demo.ModelError):
                demo._answer(demo.OAK_STAFF)

    def test_default_does_not_contact_a_model(self):
        with patch.object(demo, "complete") as ask, redirect_stdout(io.StringIO()):
            demo.run()
        ask.assert_not_called()

    def test_each_user_gets_only_the_expected_context(self):
        output = io.StringIO()
        with redirect_stdout(output):
            demo.run()
        header, sam, jo, ari, elm, revoked = output.getvalue().strip().split("\n\n")
        self.assertIn(demo.QUESTION, header)
        self.assertIn("top 1", header)
        for block, expected in (
            (sam, demo.OAK_PLAN),
            (jo, demo.OAK_STAFF),
            (ari, "No matching context."),
            (elm, demo.ELM_PLAN),
            (revoked, demo.OAK_STAFF),
        ):
            with self.subTest(block=block):
                self.assertEqual(block.splitlines()[-1].strip(), expected)
                for other in set(demo.PASSAGES) - {expected}:
                    self.assertNotIn(other, block)

    def test_missing_optional_dependency_explains_installation(self):
        with patch.dict("sys.modules", {"sentence_transformers": None}):
            with self.assertRaisesRegex(SystemExit, "pip install"):
                demo.run(semantic=True)
