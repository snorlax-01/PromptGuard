"""Regressions for the full-repository review findings. Synthetic data only."""
import contextlib
import io
import json
import os
import sys
import textwrap
import unittest
from unittest import mock

from promptguard import installer
from promptguard.adapters.claude import ClaudeAdapter
from promptguard.cli import main
from promptguard.core import config as pg_config
from promptguard.core import runner
from promptguard.secrets_store import SecretStore
from tests.detectors_util import pipeline_for
from tests.helpers import TempHome, run_hook

EMAIL_ACK = {"policy": {"prompt": {"by_type": {"EMAIL": "allow_with_ack"}}}}
SECRET = "SynthSecret42x"   # synthetic; valid inside an e-mail domain label


class OverlapTest(unittest.TestCase):
    """#1 an enclosing EMAIL must not discard a stricter nested finding."""

    def setUp(self):
        self.home = TempHome(config=EMAIL_ACK)

    def tearDown(self):
        self.home.cleanup()

    def test_rrn_inside_email_blocks_even_with_ack(self):
        proc = run_hook(self.home.path, "claude", "UserPromptSubmit", {"prompt": "[pii-ok] 9001011234567@example.com"})
        self.assertEqual(proc.returncode, 2)
        self.assertIn("RRN", proc.stderr)
        self.assertNotIn("[pii-ok] 를 붙여", proc.stderr)

    def test_secret_inside_email_domain_is_found_and_never_shown(self):
        SecretStore(self.home.path).add("t", SECRET)
        text = "[pii-ok] user@%s.example.com" % SECRET
        findings = pipeline_for(self.home.path).inspect(text)
        self.assertIn("SECRET", [f.type for f in findings])
        for f in findings:
            self.assertNotIn(SECRET, f.masked)
        proc = run_hook(self.home.path, "claude", "UserPromptSubmit", {"prompt": text})
        self.assertEqual(proc.returncode, 2)
        self.assertNotIn(SECRET, proc.stderr)
        with open(os.path.join(self.home.path, "audit.jsonl"), encoding="utf-8") as f:
            self.assertNotIn(SECRET, f.read())


class MissingKeyTest(unittest.TestCase):
    """#2 registrations without secret.key must fail closed, not pass."""

    def test_hook_blocks_when_key_missing(self):
        home = TempHome()
        try:
            SecretStore(home.path).add("t", SECRET)
            os.remove(os.path.join(home.path, "secret.key"))
            proc = run_hook(home.path, "claude", "UserPromptSubmit", {"prompt": "x " + SECRET})
            self.assertEqual(proc.returncode, 2)
            self.assertIn("fail-closed", proc.stderr)
        finally:
            home.cleanup()


class DetectorEdgeTest(unittest.TestCase):
    def setUp(self):
        self.home = TempHome()
        self.pipeline = pipeline_for(self.home.path)

    def tearDown(self):
        self.home.cleanup()

    def types(self, text):
        return [f.type for f in self.pipeline.inspect(text)]

    def test_card_next_to_other_numbers(self):   # #3
        for text in ("2024 4111 1111 1111 1111", "4111 1111 1111 1111 2024", "주문 12 4111-1111-1111-1111"):
            with self.subTest(text=text):
                self.assertEqual(self.types(text), ["CARD"])

    def test_korean_international_landline(self):   # #8
        for text in ("+82-2-000-1234", "+82 31 000 1234", "+82-70-0000-1234"):
            with self.subTest(text=text):
                self.assertEqual(self.types(text), ["PHONE"])


class WindowsQuoteTest(unittest.TestCase):
    """#4 Git Bash expands $() and backticks inside double quotes."""

    def test_rejects_bash_substitution(self):
        for bad in (r"C:\Users\Prompt$(touch marker)\bin\promptguard", r"C:\Users\a`id`\bin\promptguard"):
            with mock.patch.object(sys, "platform", "win32"), mock.patch.object(installer, "ENTRY", bad):
                with self.assertRaises(ValueError):
                    installer.hook_command("claude")("UserPromptSubmit")


class InstallerSettingsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TempHome()
        self.home = os.path.join(self.tmp.path, "home")
        self.project = os.path.join(self.tmp.path, "project")
        os.makedirs(os.path.join(self.home, ".claude"))
        self.settings = os.path.join(self.home, ".claude", "settings.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_shared_entry_keeps_sibling_commands(self):   # #5
        ours = installer.hook_command("claude")("UserPromptSubmit")
        with open(self.settings, "w") as f:
            json.dump({"hooks": {"UserPromptSubmit": [{"hooks": [
                {"type": "command", "command": "echo mine"}, {"type": "command", "command": ours}]}]}}, f)
        installer.uninstall(ClaudeAdapter(), "user", self.home, self.project, apply=True)
        with open(self.settings) as f:
            self.assertEqual(json.load(f), {"hooks": {"UserPromptSubmit": [{"hooks": [
                {"type": "command", "command": "echo mine"}]}]}})

    def test_rapid_writes_keep_original_backup(self):   # #7
        with open(self.settings, "w") as f:
            json.dump({"model": "opus"}, f)
        first = installer.install(ClaudeAdapter(), "user", self.home, self.project, apply=True)["backup"]
        second = installer.uninstall(ClaudeAdapter(), "user", self.home, self.project, apply=True)["backup"]
        self.assertNotEqual(first, second)
        with open(first) as f:
            self.assertEqual(json.load(f), {"model": "opus"})

    def test_unreadable_settings_is_an_error(self):   # #6
        with open(self.settings, "w") as f:
            f.write("{not json")
        with self.assertRaises(installer.SettingsError):
            installer.has_any(ClaudeAdapter(), "user", self.home, self.project)


class PurgeUnreadableTest(unittest.TestCase):
    """#6 uninstall must not report success, and purge must refuse, when settings are unreadable."""

    def setUp(self):
        self.tmp = TempHome()
        self.state = os.path.join(self.tmp.path, "state")
        self.home = os.path.join(self.tmp.path, "home")
        self.project = os.path.join(self.tmp.path, "project")
        self.cli("install", "--cli", "claude", "--scope", "user", "--apply")
        self.cli("secret", "add", "--label", "t", "--stdin", stdin=SECRET + "\n")
        settings = os.path.join(self.home, ".claude", "settings.json")
        with open(settings, encoding="utf-8") as f:
            text = f.read()
        with open(settings, "w", encoding="utf-8") as f:
            f.write(text + "\n,broken")

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, *argv, stdin=""):
        argv = list(argv)
        if argv[0] in ("install", "uninstall", "purge"):
            argv += ["--project-dir", self.project, "--home-dir", self.home]
        out = io.StringIO()
        old, sys.stdin = sys.stdin, io.StringIO(stdin)
        try:
            with contextlib.redirect_stdout(out):
                code = main(["--home", self.state] + argv)
        finally:
            sys.stdin = old
        return code, out.getvalue()

    def test_uninstall_fails_and_purge_refuses(self):
        code, _ = self.cli("uninstall", "--cli", "all", "--scope", "all", "--apply")
        self.assertNotEqual(code, 0)
        code, _ = self.cli("purge", "--apply")
        self.assertEqual(code, 1)
        self.assertTrue(os.path.exists(os.path.join(self.state, "secrets.json")))


class SelftestPluginTest(unittest.TestCase):
    """#9 contract tests must load the selected home's plugins."""

    def test_contract_setup_uses_selected_config(self):
        from tests.contract.test_contracts import ContractTest
        home = TempHome(config={"plugins": ["promptguard_no_such_plugin"]})
        try:
            with mock.patch.dict(os.environ, {"PROMPTGUARD_SELFTEST_HOME": home.path}):
                case = ContractTest("test_detectors")
                with self.assertRaises(ImportError):
                    case.setUp()
                case.home.cleanup()
        finally:
            home.cleanup()

    def test_selftest_passes_home(self):
        import unittest as ut
        with mock.patch.dict(os.environ, {}), \
                mock.patch.object(ut.defaultTestLoader, "discover", return_value=ut.TestSuite()), \
                contextlib.redirect_stderr(io.StringIO()):
            main(["--home", "/tmp/pg-selected", "selftest"])
            self.assertEqual(os.environ["PROMPTGUARD_SELFTEST_HOME"], os.path.abspath("/tmp/pg-selected"))


class CustomAdapterFailClosedTest(unittest.TestCase):
    """#10 a pipeline error on a custom adapter's prompt event must block."""

    def test_custom_prompt_event_blocks_when_pipeline_fails(self):
        plugins = TempHome()
        with open(os.path.join(plugins.path, "pg_custom_cli.py"), "w") as f:
            f.write(textwrap.dedent("""
                from promptguard.adapters.claude import ClaudeAdapter
                from promptguard.core.interfaces import PROMPT

                class Custom(ClaudeAdapter):
                    name = "custom"
                    hook_events = {"MyPromptEvent": PROMPT}

                def register(reg):
                    reg.add("adapter", "custom", Custom)
            """))
        home = TempHome(config={"plugin_paths": [plugins.path], "plugins": ["pg_custom_cli"],
                                "detectors": {"broken": {"type": "no_such_detector"}}})
        try:
            proc = run_hook(home.path, "custom", "MyPromptEvent", {"prompt": "hi"})
            self.assertEqual(proc.returncode, 2, proc.stderr)
        finally:
            home.cleanup()
            plugins.cleanup()


class MissingDefaultConfigTest(unittest.TestCase):
    """#11 a missing config/default.json is an error and the hook fails closed."""

    def test_missing_default_raises_and_blocks(self):
        home = TempHome()
        try:
            with mock.patch.object(pg_config, "DEFAULT_CONFIG", os.path.join(home.path, "nope.json")):
                with self.assertRaises(FileNotFoundError):
                    pg_config.load_config(home.path)
                reply = runner.run_hook("claude", "UserPromptSubmit",
                                        json.dumps({"prompt": "user@example.com"}), home=home.path)
            self.assertEqual(reply.exit_code, 2)
        finally:
            home.cleanup()


if __name__ == "__main__":
    unittest.main()
