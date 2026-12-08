"""Windows support. Branches are exercised by patching sys.platform, so this runs on any OS.
Real-CLI behaviour on Windows is checked separately with scripts/verify-windows.ps1."""
import json
import os
import shlex
import sys
import unittest
from unittest import mock

from promptguard import doctor, installer, osenv, removal
from promptguard.adapters.claude import ClaudeAdapter
from promptguard.adapters.codex import CodexAdapter
from promptguard.adapters.gemini import GeminiAdapter
from promptguard.core import config as pg_config
from tests.helpers import TempHome, run_hook_raw

WIN_PY = r"C:\Users\Kim Dev\AppData\Local\Programs\Python\Python312\python.exe"
WIN_ENTRY = r"C:\Users\Kim Dev\PromptGuard\bin\promptguard"
PII_KO = "고객 user@example.com 에게 보낼 메일 초안 써줘"
CLEAN_KO = "파이썬 피보나치 함수 써줘"


def on_windows():
    return mock.patch.object(sys, "platform", "win32")


class HookCommandTest(unittest.TestCase):
    def win_command(self, executable=WIN_PY, entry=WIN_ENTRY, home=None):
        with on_windows(), mock.patch.object(sys, "executable", executable), \
                mock.patch.object(installer, "ENTRY", entry):
            return installer.hook_command("claude", home)("UserPromptSubmit")

    def test_windows_double_quotes_and_forward_slashes(self):
        cmd = self.win_command()
        self.assertEqual(cmd, '"C:/Users/Kim Dev/AppData/Local/Programs/Python/Python312/python.exe" '
                              '"C:/Users/Kim Dev/PromptGuard/bin/promptguard" hook claude UserPromptSubmit')
        self.assertNotIn("'", cmd)
        self.assertNotIn("\\", cmd)

    def test_windows_home_is_quoted(self):
        cmd = self.win_command(home=r"C:\Users\Kim Dev\pg home")
        self.assertIn('--home "C:/Users/Kim Dev/pg home" hook claude', cmd)

    def test_windows_rejects_cmd_metacharacters(self):
        for bad in (r"C:\Users\100%\PromptGuard\bin\promptguard", r"C:\Users\a!b\PromptGuard\bin\promptguard",
                    'C:\\Users\\a"b\\PromptGuard\\bin\\promptguard'):
            with self.assertRaises(ValueError):
                self.win_command(entry=bad)

    def test_windows_command_is_recognised_as_ours(self):
        entry = {"hooks": [{"type": "command", "command": self.win_command()}]}
        self.assertTrue(installer._is_ours(entry))

    def test_posix_command_unchanged(self):
        """Existing macOS/Linux installs must not see a diff after this change."""
        with mock.patch.object(sys, "platform", "darwin"):
            cmd = installer.hook_command("claude")("UserPromptSubmit")
        expected = "%s %s hook claude UserPromptSubmit" % (shlex.quote(sys.executable), shlex.quote(installer.ENTRY))
        self.assertEqual(cmd, expected)

    def test_windowsapps_python_warns(self):
        stub = r"C:\Users\kim\AppData\Local\Microsoft\WindowsApps\python3.exe"
        with on_windows():
            self.assertIsNotNone(installer.windows_python_warning(stub))
            self.assertIsNone(installer.windows_python_warning(WIN_PY))
        with mock.patch.object(sys, "platform", "darwin"):
            self.assertIsNone(installer.windows_python_warning(stub))


class WindowsInstallTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TempHome()
        self.home = os.path.join(self.tmp.path, "home")
        self.project = os.path.join(self.tmp.path, "project")

    def tearDown(self):
        self.tmp.cleanup()

    def test_install_and_uninstall_roundtrip_with_windows_commands(self):
        with on_windows(), mock.patch.object(sys, "executable", WIN_PY), \
                mock.patch.object(installer, "ENTRY", WIN_ENTRY):
            for adapter in (ClaudeAdapter(), GeminiAdapter(), CodexAdapter()):
                installer.install(adapter, "project", self.home, self.project, apply=True)
                self.assertTrue(installer.is_installed(adapter, "project", self.home, self.project), adapter.name)
                path = adapter.settings_path("project", self.home, self.project)
                with open(path, encoding="utf-8") as f:
                    hooks = json.load(f)["hooks"]
                commands = [h["command"] for entries in hooks.values() for e in entries for h in e["hooks"]]
                self.assertTrue(commands)
                for cmd in commands:
                    self.assertIn('"C:/Users/Kim Dev/PromptGuard/bin/promptguard" hook ' + adapter.name, cmd)
                installer.uninstall(adapter, "project", self.home, self.project, apply=True)
                self.assertFalse(installer.has_any(adapter, "project", self.home, self.project), adapter.name)

    def test_managed_scope_rejected_on_windows(self):
        with on_windows(), mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GEMINI_CLI_SYSTEM_SETTINGS_PATH", None)
            for adapter in (ClaudeAdapter(), GeminiAdapter(), CodexAdapter()):
                with self.assertRaises(ValueError):
                    adapter.settings_path("managed", self.home, self.project)
                self.assertFalse(installer.has_any(adapter, "managed", self.home, self.project))

    def test_managed_config_absent_on_windows(self):
        with on_windows(), mock.patch.dict(os.environ, {"PROMPTGUARD_MANAGED_CONFIG": ""}):
            os.environ.pop("PROMPTGUARD_MANAGED_CONFIG")
            self.assertIsNone(pg_config.managed_config_path())
            self.assertIsNone(removal.managed_config())
            cfg = pg_config.load_config(self.tmp.path)
            self.assertEqual([s["layer"] for s in cfg["_sources"]], ["default"])
            self.assertIn("Remove-Item", removal.remove_hint(r"C:\x\config.json"))

    def test_doctor_runs_on_windows(self):
        with on_windows(), mock.patch.object(osenv, "windows_acl_problem", return_value=None):
            rep = doctor.report(self.home, self.project, self.tmp.path)
        self.assertNotIn("managed", rep["clis"]["claude"]["install_state"])
        self.assertFalse(any("chmod" in p for p in rep["problems"]))


class AclParsingTest(unittest.TestCase):
    def icacls(self, stdout):
        result = mock.Mock(stdout=stdout, returncode=0)
        with mock.patch("subprocess.run", return_value=result), \
                mock.patch.dict(os.environ, {"USERNAME": "kim"}):
            return osenv.windows_acl_problem(r"C:\Users\kim\.promptguard")

    def test_private_acl_ok(self):
        out = ("C:\\Users\\kim\\.promptguard DESKTOP-1\\kim:(OI)(CI)(F)\n"
               "                           NT AUTHORITY\\SYSTEM:(OI)(CI)(F)\n"
               "                           BUILTIN\\Administrators:(OI)(CI)(F)\n\n"
               "Successfully processed 1 files; Failed processing 0 files\n")
        self.assertIsNone(self.icacls(out))

    def test_other_principal_reported(self):
        out = ("C:\\Users\\kim\\.promptguard DESKTOP-1\\kim:(OI)(CI)(F)\n"
               "                           BUILTIN\\Users:(OI)(CI)(RX)\n")
        self.assertIn("BUILTIN\\Users", self.icacls(out))


class EncodingTest(unittest.TestCase):
    """Korean Windows uses cp949 as the locale encoding while CLIs send UTF-8 on stdin.
    Before the fix the hook crashed with exit 1, which Claude Code treats as non-blocking:
    the prompt went out unchecked."""

    def setUp(self):
        self.home = TempHome()

    def tearDown(self):
        self.home.cleanup()

    def run_cp949(self, prompt, cli="claude", event="UserPromptSubmit"):
        data = json.dumps({"prompt": prompt}, ensure_ascii=False).encode("utf-8")
        return run_hook_raw(self.home.path, cli, event, data, PYTHONIOENCODING="cp949", PYTHONUTF8="0")

    def test_korean_pii_blocked_under_cp949(self):
        proc = self.run_cp949(PII_KO)
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn("개인정보", proc.stderr)
        self.assertIn("us***@example.com", proc.stderr)

    def test_korean_clean_prompt_passes_under_cp949(self):
        proc = self.run_cp949(CLEAN_KO)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_gemini_korean_under_cp949(self):
        proc = self.run_cp949(PII_KO, cli="gemini", event="BeforeAgent")
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["decision"], "deny")

    def test_utf8_bom_accepted(self):
        data = b"\xef\xbb\xbf" + json.dumps({"prompt": PII_KO}, ensure_ascii=False).encode("utf-8")
        proc = run_hook_raw(self.home.path, "claude", "UserPromptSubmit", data)
        self.assertEqual(proc.returncode, 2, proc.stderr)

    def test_undecodable_input_fails_closed(self):
        proc = run_hook_raw(self.home.path, "claude", "UserPromptSubmit", b'{"prompt": "\xff\xfe"}')
        self.assertEqual(proc.returncode, 2, proc.stderr)


if __name__ == "__main__":
    unittest.main()


class WindowsSecretFileTest(unittest.TestCase):
    """secret.key / secrets.json get a user-only ACL before any content is written."""

    def setUp(self):
        self.tmp = TempHome()

    def tearDown(self):
        self.tmp.cleanup()

    def test_acl_restricted_while_file_is_empty(self):
        from promptguard.secrets_store import SecretStore
        sizes = []

        def fake_restrict(path):
            sizes.append((os.path.basename(path), os.path.getsize(path)))
            return True

        with on_windows(), mock.patch.object(osenv, "restrict_windows_acl", side_effect=fake_restrict):
            SecretStore(self.tmp.path).add("t", "Synthetic-Secret-1")
        self.assertIn(("secret.key.tmp", 0), sizes)
        self.assertIn(("secrets.json.tmp", 0), sizes)

    def test_registration_fails_when_acl_cannot_be_set(self):
        from promptguard.secrets_store import SecretStore
        with on_windows(), mock.patch.object(osenv, "restrict_windows_acl", return_value=False):
            with self.assertRaises(PermissionError):
                SecretStore(self.tmp.path).add("t", "Synthetic-Secret-1")
        self.assertEqual([n for n in os.listdir(self.tmp.path) if n.startswith("secret")], [])
