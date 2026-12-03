import subprocess
import unittest

from engine.model_advisory import advisory


class ModelAdvisoryTest(unittest.TestCase):
    def test_strictly_constrained_and_no_headlines_passed_to_model(self):
        def execute(cmd, **kwargs):
            self.assertIn("--offline", cmd)
            self.assertIn("--grammar", cmd)
            self.assertNotIn("malicious text", " ".join(cmd))
            self.assertEqual(kwargs["timeout"], 60)
            return subprocess.CompletedProcess(cmd, 0, "check_session_liquidity\n", "")
        result = advisory({"divergence_review": [{"headline": "malicious text"}]}, "runtime", "model", execute)
        self.assertEqual(result["status"], "experimental_advisory")
        self.assertEqual(result["triage"], "check_session_liquidity")

    def test_unstructured_output_is_not_used(self):
        def execute(cmd, **kwargs):
            return subprocess.CompletedProcess(cmd, 0, "Buy gold", "")
        self.assertIsNone(advisory({"divergence_review": [{}]}, "runtime", "model", execute)["triage"])

    def test_no_model_call_without_a_divergence(self):
        def execute(*args, **kwargs):
            self.fail("unexpected model call")
        self.assertEqual(advisory({}, "runtime", "model", execute)["status"], "not_applicable")
