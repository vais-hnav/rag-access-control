import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from rag_access_control import demo


class DemoTest(unittest.TestCase):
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
