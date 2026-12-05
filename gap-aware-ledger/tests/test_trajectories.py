import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "trajectories"))
import check  # noqa: E402
import mine  # noqa: E402


def view(path, start, stop, total):
    body = "\n".join(f"{n}:    line {n}" for n in range(start, stop + 1))
    below = total - stop
    return f"[File: /repo/{path} ({total} lines total)]\n{body}\n({below} more lines below)\n"


def run(*steps):
    traj = [{"role": "system", "text": "", "system_prompt": "", "mask": False, "cutoff_date": ""}]
    traj += [{"role": r, "text": t, "system_prompt": None, "mask": False, "cutoff_date": ""} for r, t in steps]
    return pd.DataFrame([{"instance_id": "o__r-1", "model_name": "m", "trajectory": traj}])


class Mine(unittest.TestCase):
    def claims(self, *steps):
        return [{**c, "gap": mine.is_gap_claim(c)} for c in mine.mine(run(*steps))]

    def test_claim_after_partial_view_is_a_gap_claim(self):
        [c] = self.claims(("ai", "open pkg/a.py"), ("user", view("pkg/a.py", 1, 100, 400)),
                          ("ai", "The `Foo` class is not defined in `a.py`. Let's look elsewhere."))
        self.assertTrue(c["gap"])
        self.assertEqual((c["file"], c["term"], c["lines_seen"], c["lines_total"]), ("pkg/a.py", "Foo", 100, 400))

    def test_search_before_the_claim_counts_as_coverage(self):
        [c] = self.claims(("user", view("pkg/a.py", 1, 100, 400)),
                          ("ai", 'search_file "Foo" pkg/a.py'),
                          ("user", 'No matches found for "Foo" in /repo/pkg/a.py'),
                          ("ai", "`Foo` is not present in this file."))
        self.assertTrue(c["searched"])
        self.assertFalse(c["gap"])

    def test_search_in_the_same_reply_comes_after_the_claim(self):
        [c] = self.claims(("user", view("pkg/a.py", 1, 100, 400)),
                          ("ai", "`Foo` is not present in this file.\n```\nsearch_dir \"Foo\"\n```"))
        self.assertTrue(c["gap"])

    def test_hedged_and_fully_viewed_claims_are_not_gap_claims(self):
        hedged = self.claims(("user", view("pkg/a.py", 1, 100, 400)),
                             ("ai", "`Foo` is not defined in this file so far."))
        full = self.claims(("user", view("pkg/a.py", 1, 90, 90).replace("(0 more lines below)\n", "")),
                           ("ai", "`Foo` is not defined in this file."))
        self.assertFalse(hedged[0]["gap"])
        self.assertFalse(full[0]["gap"])

    def test_file_does_not_contain_form(self):
        [c] = self.claims(("user", view("pkg/a.py", 1, 100, 400)), ("ai", "The `a.py` file does not contain the `bar` method."))
        self.assertEqual((c["term"], c["verb"]), ("bar", "contain"))


class Check(unittest.TestCase):
    SRC = "import os\n\n\nclass Foo:\n    pass\n\n\ndef helper():\n    return Foo()\n"

    def test_definition_claim(self):
        self.assertTrue(check.verdict(self.SRC, "Foo", "defined")["claim_wrong"])
        self.assertFalse(check.verdict(self.SRC, "Bar", "defined")["claim_wrong"])

    def test_mention_claim_uses_any_occurrence(self):
        v = check.verdict(self.SRC, "os", "contain")
        self.assertTrue(v["claim_wrong"])
        self.assertFalse(v["defined"])
        self.assertEqual(v["first_line"], 1)

    def test_dotted_term_uses_last_part(self):
        self.assertTrue(check.verdict(self.SRC, "module.helper", "defined")["claim_wrong"])


import capped  # noqa: E402
import mini_swe  # noqa: E402
import rerun  # noqa: E402


class Capped(unittest.TestCase):
    def test_cap_of(self):
        self.assertEqual(capped.cap_of('grep -rn "foo" src | head -20'), 20)
        self.assertEqual(capped.cap_of("grep -rn foo src | head"), 10)
        self.assertEqual(capped.cap_of("grep -m 5 foo f.py"), 5)
        self.assertIsNone(capped.cap_of("sed -n '1,80p' f.py | head -5"))  # not a search
        self.assertIsNone(capped.cap_of("grep -rn foo src"))

    def test_follow_up_detection(self):
        self.assertTrue(capped.followed_up("foo", 20, ['grep -rn "foo" src | wc -l']))
        self.assertTrue(capped.followed_up("foo", 20, ['grep -rn "foo" src']))
        self.assertTrue(capped.followed_up("foo", 20, ['grep -rn "foo" src | head -100']))
        self.assertFalse(capped.followed_up("foo", 20, ['grep -rn "foo" src | head -20', "cat setup.py"]))
        self.assertIsNone(capped.followed_up("x", 20, []))

    def test_pairs_and_normalize_chat_format(self):
        traj = {"messages": [
            {"role": "system", "content": "s"}, {"role": "user", "content": "u"},
            {"role": "assistant", "content": "", "reasoning_content": "look for foo",
             "tool_calls": [{"function": {"arguments": '{"command": "grep -rn foo . | head -2"}'}}]},
            {"role": "tool", "content": "<returncode>0</returncode>\n<output>\na.py:1:foo\nb.py:2:foo\n</output>"}]}
        steps = mini_swe.normalize(traj)
        self.assertEqual(steps[0]["text"], "look for foo")
        [(cmd, out)] = capped.pairs(steps)
        self.assertEqual(len(capped.body(out).splitlines()), 2)


import harnesses  # noqa: E402


class Harnesses(unittest.TestCase):
    def test_text_format(self):
        traj = {"messages": [
            {"role": "system", "content": "s"}, {"role": "user", "content": "task"},
            {"role": "assistant", "content": "THOUGHT: look\n\n```bash\ngrep -rn foo . | head -2\n```"},
            {"role": "user", "content": "<returncode>0</returncode>\n<output>\na\nb\n</output>"}]}
        fmt, pr = harnesses.pairs(traj)
        self.assertEqual(fmt, "text")
        self.assertEqual(pr[0][0], "grep -rn foo . | head -2")

    def test_sonar_format(self):
        traj = [
            {"role": "system", "additional_kwargs": "{}", "blocks": "[]"},
            {"role": "assistant", "blocks": "[]", "additional_kwargs": {"tool_calls": [
                {"id": "t1", "function": {"name": "bash", "arguments": '{"command": "grep -rn foo . | head -5"}'}}]}},
            {"role": "tool", "additional_kwargs": "{'tool_call_id': 't1'}", "blocks": "[{'block_type': 'text', 'text': 'a.py:1:foo'}]"}]
        fmt, pr = harnesses.pairs(traj)
        self.assertEqual(fmt, "sonar")
        self.assertEqual(pr, [("grep -rn foo . | head -5", "a.py:1:foo")])

    def test_openhands_format(self):
        traj = [
            {"role": "system", "content": "s"},
            {"role": "assistant", "content": "[]", "tool_calls": "[{'id': 'c1', 'type': 'function', 'function': "
             "{'name': 'execute_bash', 'arguments': '{\"command\":\"grep -R x .\"}'}}]"},
            {"role": "tool", "tool_call_id": "c1", "name": "execute_bash", "content": "[{'type': 'text', 'text': 'a.py:1:x'}]"}]
        fmt, pr = harnesses.pairs(traj)
        self.assertEqual(fmt, "openhands")
        self.assertEqual(pr, [("grep -R x .", "a.py:1:x")])


class Rerun(unittest.TestCase):
    def test_search_outcomes(self):
        from unittest.mock import patch
        import subprocess
        with tempfile.TemporaryDirectory() as tree:
            Path(tree, "sample").write_text("hello\n")
            def replay(cmd):
                return rerun.run(rerun.replay_stages(cmd), tree)
            self.assertEqual(replay("grep hello sample | head"), ("ok", ["hello"]))
            self.assertEqual(replay("grep absent sample | head"), ("no_matches", []))
            self.assertEqual(replay("grep hello missing | sort | head"), ("execution_error", []))
            self.assertEqual(replay("cat missing | grep hello | head"), ("execution_error", []))
            self.assertEqual(replay("python script.py | head"), ("unsupported", []))
            with patch.object(rerun.subprocess, "run", side_effect=subprocess.TimeoutExpired("grep", 60)):
                self.assertEqual(replay("grep hello sample | head"), ("timeout", []))

    def test_strip_cap_removes_only_the_head(self):
        self.assertEqual(rerun.strip_cap('grep -rn "a\\|b" src | head -20'), "grep -rn 'a\\|b' src")
        self.assertEqual(rerun.strip_cap('find . -name "*.py" | grep -E "(x|y)" | head'), "find . -name '*.py' | grep -E '(x|y)'")

    def test_strip_cap_refuses_anything_but_search(self):
        for cmd in ("find . -name x -delete | head", "grep x f > out | head", "cat f | xargs rm | head",
                    "git log | grep x | head", "grep $(whoami) f | head", "grep x f || rm -rf / | head",
                    "python -c 'print(1)' | grep 1 | head"):
            self.assertIsNone(rerun.strip_cap(cmd), cmd)

    def test_gold_files(self):
        patch = "diff --git a/pkg/a.py b/pkg/a.py\n--- a/pkg/a.py\n+++ b/pkg/a.py\n"
        self.assertEqual(rerun.gold_files(patch), {"pkg/a.py"})


if __name__ == "__main__":
    unittest.main()
