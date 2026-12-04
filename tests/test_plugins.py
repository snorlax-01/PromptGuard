"""External plugins load through config alone, without touching the core."""
import os
import unittest

from tests.helpers import REPO, TempHome, run_hook

PLUGIN_CONFIG = {
    "plugin_paths": [os.path.join(REPO, "examples", "plugins")],
    "plugins": ["corp_employee_id"],
    "detectors": {"employee_id": {"type": "employee_id", "enabled": True, "prefix": "EMP"}},
    "policy": {"prompt": {"by_type": {"EMPLOYEE_ID": "allow_with_ack"}}},
}


class ExamplePluginTest(unittest.TestCase):
    def setUp(self):
        self.home = TempHome(config=PLUGIN_CONFIG)

    def tearDown(self):
        self.home.cleanup()

    def test_plugin_detector_blocks_with_ack_option(self):
        proc = run_hook(self.home.path, "claude", "UserPromptSubmit", {"prompt": "사번 EMP-123456 휴가 신청서"})
        self.assertEqual(proc.returncode, 2)
        self.assertIn("EMPLOYEE_ID", proc.stderr)
        self.assertNotIn("EMP-123456", proc.stderr)
        self.assertIn("[pii-ok]", proc.stderr)

    def test_plugin_ack(self):
        proc = run_hook(self.home.path, "claude", "UserPromptSubmit", {"prompt": "[pii-ok] 사번 EMP-123456"})
        self.assertEqual(proc.returncode, 0)


if __name__ == "__main__":
    unittest.main()
