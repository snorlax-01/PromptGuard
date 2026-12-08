import os
import subprocess
import sys
import unittest

from promptguard.secrets_edit import MASK, EditError, editor_command, edit, parse, plan, render
from promptguard.secrets_store import SecretStore
from tests.helpers import ENTRY, TempHome

OLD = "Synthetic-Old-1"   # synthetic values only
NEW = "Synthetic-New-2"


def fake_editor(new_content, seen):
    """Stand-in for the user's editor: records the path and the template, writes new content."""
    def run(cmd):
        path = cmd[-1]
        seen["path"] = path
        with open(path, encoding="utf-8") as f:
            seen["template"] = f.read()
        if new_content is not None:
            with open(path, "w", encoding="utf-8") as f:
                f.write(new_content)
        return 0
    return run


class ParsePlanTest(unittest.TestCase):
    def test_parse_skips_comments_and_keeps_equals_in_value(self):
        rows = parse("# c\n\n a = b=c=d-1 \n")
        self.assertEqual(rows, [("a", "b=c=d-1")])

    def test_errors_never_quote_values(self):
        with self.assertRaises(EditError) as cm:
            parse("x = short\nno-equals-line-Secret\n")
        msg = str(cm.exception)
        self.assertNotIn("short", msg)
        self.assertNotIn("no-equals-line-Secret", msg)

    def test_duplicate_label(self):
        with self.assertRaises(EditError):
            parse("a = %s\na = %s\n" % (OLD, NEW))

    def test_plan(self):
        entries = [{"label": "keep"}, {"label": "change"}, {"label": "gone"}]
        add, keep, remove = plan(entries, [("keep", MASK), ("change", NEW), ("fresh", OLD)])
        self.assertEqual(add, [("change", NEW), ("fresh", OLD)])
        self.assertEqual(keep, ["keep"])
        self.assertEqual(remove, ["gone"])

    def test_mask_for_unknown_label_is_error(self):
        with self.assertRaises(EditError):
            plan([], [("new", MASK)])

    def test_vim_gets_no_swap_and_no_viminfo(self):
        self.assertEqual(editor_command("/f", {"EDITOR": "vim"}), ["vim", "-n", "-i", "NONE", "/f"])
        self.assertEqual(editor_command("/f", {"VISUAL": "code --wait"}), ["code", "--wait", "/f"])


class EditFlowTest(unittest.TestCase):
    def setUp(self):
        self.home = TempHome()
        self.store = SecretStore(self.home.path)
        self.store.add("기존", OLD)
        self.store.add("지울것", "Synthetic-Del-3")

    def tearDown(self):
        self.home.cleanup()

    def _edit(self, content, answers=("y",)):
        seen, out, answers = {}, [], list(answers)
        code = edit(self.store, run=fake_editor(content, seen), ask=lambda _: answers.pop(0), out=out.append)
        return code, seen, out

    def test_template_masks_existing_values(self):
        _, seen, _ = self._edit(None)
        self.assertIn("기존 = %s" % MASK, seen["template"])
        self.assertNotIn(OLD, seen["template"])

    def test_add_keep_remove_and_temp_file_deleted(self):
        code, seen, out = self._edit("기존 = %s\n새것 = %s\n" % (MASK, NEW))
        self.assertEqual(code, 0)
        self.assertEqual(sorted(e["label"] for e in self.store.entries()), ["기존", "새것"])
        self.assertEqual([l for l, *_ in self.store.find("x %s y" % NEW)], ["새것"])
        self.assertEqual([l for l, *_ in self.store.find(OLD)], ["기존"])
        self.assertFalse(os.path.exists(seen["path"]))
        self.assertFalse(os.path.exists(os.path.dirname(seen["path"])))
        self.assertNotIn(NEW, "\n".join(out))
        for name in os.listdir(self.home.path):
            with open(os.path.join(self.home.path, name), "rb") as f:
                self.assertNotIn(NEW.encode(), f.read())

    def test_unchanged_does_nothing(self):
        code, _, out = self._edit(None)
        self.assertEqual(code, 0)
        self.assertIn("변경 없음.", out)
        self.assertEqual(len(self.store.entries()), 2)

    def test_declining_removal_changes_nothing(self):
        code, _, _ = self._edit("", answers=("n",))
        self.assertEqual(code, 1)
        self.assertEqual(len(self.store.entries()), 2)

    def test_invalid_then_abort_changes_nothing(self):
        code, seen, _ = self._edit("기존 = short\n", answers=("n",))
        self.assertEqual(code, 1)
        self.assertEqual(len(self.store.entries()), 2)
        self.assertFalse(os.path.exists(seen["path"]))


class NoTtyTest(unittest.TestCase):
    def test_refuses_without_terminal(self):
        home = TempHome()
        try:
            proc = subprocess.run([sys.executable, ENTRY, "--home", home.path, "secret", "edit"],
                                  input="", capture_output=True, encoding="utf-8", errors="replace",
                                  timeout=30)   # the CLI writes UTF-8 whatever the locale (cp949)
            self.assertEqual(proc.returncode, 2)
            self.assertIn("별도 터미널", proc.stdout)
        finally:
            home.cleanup()
