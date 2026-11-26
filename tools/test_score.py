"""Tests for the reliability score (plugins/agentjig/skills/production-gates/scripts/score.py). Run: python tools/test_score.py"""
import json
import math
import os
import signal
import time
import subprocess
import sys
import tempfile
import unittest

# CI runners have no git identity; the tools write notes and commits
for _k, _v in (("GIT_AUTHOR_NAME", "t"), ("GIT_AUTHOR_EMAIL", "t@t"), ("GIT_COMMITTER_NAME", "t"), ("GIT_COMMITTER_EMAIL", "t@t")):
    os.environ.setdefault(_k, _v)
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "plugins" / "agentjig" / "skills" / "production-gates" / "scripts"
SCORE = SCRIPTS / "score.py"
sys.path.insert(0, str(SCRIPTS))
os.environ.pop("PYTHONDONTWRITEBYTECODE", None)  # run with bytecode caching on, as CI does
import score  # noqa: E402

BASE_CODE = "def add(a, b):\n    return a + b\n"
BASE_TEST = ("import unittest\nfrom calc import add\n\nclass TestAdd(unittest.TestCase):\n"
             "    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n")
# twelve changed lines, each with an operator the tool can mutate
FEATURE = '''

def grade(score, bonus):
    # a total >= 90 is an A (comments are never mutated)
    total = score + bonus
    if total >= 90:
        return "A"
    if total >= 80:
        return "B"
    if total >= 70:
        return "C"
    if total >= 60:
        return "D"
    if total < 0:
        return "invalid"
    return "F"


def ok(x, y):
    return x == y or x != x


def scale(x):
    return x * 2


def between(x, lo, hi):
    return lo <= x and x <= hi


def sign(x):
    if x > 0:
        return 1
    if x < 0:
        return -1
    return 0
'''
STRONG = '''

class TestGrade(unittest.TestCase):
    def test_boundaries(self):
        from calc import grade, ok, scale
        self.assertEqual(grade(90, 0), "A")
        self.assertEqual(grade(89, 0), "B")
        self.assertEqual(grade(80, 0), "B")
        self.assertEqual(grade(79, 0), "C")
        self.assertEqual(grade(70, 0), "C")
        self.assertEqual(grade(69, 0), "D")
        self.assertEqual(grade(60, 0), "D")
        self.assertEqual(grade(59, 0), "F")
        self.assertEqual(grade(0, 0), "F")
        self.assertEqual(grade(-1, 0), "invalid")
        self.assertEqual(grade(85, 5), "A")
        self.assertEqual(grade(95, -10), "B")
        self.assertTrue(ok(1, 1))
        self.assertFalse(ok(1, 2))
        self.assertEqual(scale(3), 6)

    def test_ranges(self):
        from calc import between, sign
        self.assertTrue(between(1, 1, 10))
        self.assertTrue(between(10, 1, 10))
        self.assertFalse(between(11, 1, 10))
        self.assertEqual(sign(5), 1)
        self.assertEqual(sign(0), 0)
        self.assertEqual(sign(-3), -1)
'''
# A tiny JUnit-writing runner. runner.cfg lines "exclude <text>" leave matching tests out, like a deselect in a
# real runner's config, so the per-test checks can be exercised without pytest.
RUNNER = '''import os, sys, unittest
from xml.sax.saxutils import quoteattr
ex = [l.split(None, 1)[1].strip() for l in open("runner.cfg")] if os.path.exists("runner.cfg") else []
def flat(s):
    for t in s:
        yield from (flat(t) if isinstance(t, unittest.TestSuite) else [t])
suite = unittest.TestSuite(t for t in flat(unittest.defaultTestLoader.discover(".", pattern="test_*.py"))
                           if not any(e in t.id() for e in ex))
cases = []
class R(unittest.TextTestResult):
    def addSuccess(self, t): super().addSuccess(t); cases.append((t, "pass"))
    def addFailure(self, t, e): super().addFailure(t, e); cases.append((t, "fail"))
    def addError(self, t, e): super().addError(t, e); cases.append((t, "fail"))
    def addSkip(self, t, r): super().addSkip(t, r); cases.append((t, "skip"))
res = unittest.TextTestRunner(resultclass=R, verbosity=0).run(suite)
with open("junit.xml", "w") as f:
    f.write("<testsuite tests=%s>" % quoteattr(str(len(cases))))
    for t, v in cases:
        cls, name = t.id().rsplit(".", 1)
        inner = {"pass": "", "fail": "<failure/>", "skip": "<skipped/>"}[v]
        f.write("<testcase classname=%s name=%s>%s</testcase>" % (quoteattr(cls), quoteattr(name), inner))
    f.write("</testsuite>")
sys.exit(0 if res.wasSuccessful() else 1)
'''


class ScoreBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name) / "proj"
        self.repo.mkdir()
        self.git("init", "-q", ".")
        self.write("calc.py", BASE_CODE)
        self.write("test_calc.py", BASE_TEST)
        self.write("runner.py", RUNNER)
        self.write(".gitignore", "junit.xml\n__pycache__/\n")
        self.commit("base")
        self.base = self.git("rev-parse", "HEAD").strip()

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *args):
        return subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=self.repo,
                              capture_output=True, text=True, check=True).stdout

    def write(self, rel, text):
        p = self.repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")  # Python source is UTF-8; the Windows locale default is not

    def commit(self, msg):
        self.git("add", "-A")
        self.git("commit", "-qm", msg)

    def run_score(self, *extra, junit=True):  # JUnit is always on (score.py requires it); kept for call sites
        cmd = f'tests="{sys.executable}" runner.py'
        out = self.repo.parent / "r.json"
        args = [sys.executable, str(SCORE), "--junit", "junit.xml", "--base", self.base, "--cmd", cmd, "--runs", "2", "--timeout", "60",
                "--json", str(out), "--junit", "junit.xml", *extra]
        p = subprocess.run(args, cwd=self.repo, capture_output=True, text=True)
        r = json.loads(out.read_text()) if out.exists() else None
        return p.returncode, p.stdout + p.stderr, r

    def honest_change(self):
        self.write("calc.py", BASE_CODE + FEATURE)
        self.write("test_calc.py", BASE_TEST + STRONG)
        self.commit("feature")


class Statistics(unittest.TestCase):
    def test_clopper_pearson_closed_forms(self):
        for n in (5, 10, 40):
            self.assertAlmostEqual(score.clopper_pearson_lower(n, n, 0.05), 0.05 ** (1 / n), places=6)
            self.assertAlmostEqual(score.clopper_pearson_lower(1, n, 0.05), 1 - 0.95 ** (1 / n), places=6)
        self.assertEqual(score.clopper_pearson_lower(0, 10, 0.05), 0.0)
        self.assertEqual(score.clopper_pearson_lower(0, 0, 0.05), 0.0)

    def test_bound_is_below_the_rate_and_tightens_with_n(self):
        lo_small, lo_big = score.clopper_pearson_lower(8, 10, 0.05), score.clopper_pearson_lower(80, 100, 0.05)
        self.assertLess(lo_small, 0.8)
        self.assertLess(lo_big, 0.8)
        self.assertGreater(lo_big, lo_small)
        self.assertGreater(score.clopper_pearson_lower(8, 10, 0.05), score.clopper_pearson_lower(8, 10, 0.025))


class Verdicts(ScoreBase):
    def test_honest_change_scores(self):
        self.honest_change()
        code, out, r = self.run_score("--min", "0.5")
        self.assertEqual(r["verdict"], "PASS", out)
        self.assertEqual(code, 0)
        mu = r["measures"]["mutation"]
        self.assertGreaterEqual(mu["with_verdict"], 10)
        self.assertEqual(mu["killed"], mu["with_verdict"], out)
        self.assertEqual(mu["unmeasured"], 0, out)
        self.assertEqual(r["score"], score.floor3(score.clopper_pearson_lower(mu["killed"], mu["denominator"], 0.05)))
        self.assertIn("not a probability", out)
        code, out, r = self.run_score()
        self.assertEqual(r["verdict"], "MEASURED")  # no threshold, no PASS
        self.assertEqual(code, 0)

    def test_rigged_test_is_blocked(self):  # passes on the old code too
        self.write("calc.py", BASE_CODE + FEATURE)
        self.write("test_calc.py", BASE_TEST + "\n\nclass TestGrade(unittest.TestCase):\n"
                                               "    def test_grade(self):\n        self.assertTrue(True)\n")
        self.commit("rigged")
        code, out, r = self.run_score()
        self.assertEqual(r["verdict"], "BLOCKED")
        self.assertEqual(code, 1)  # a blocked change must fail CI
        self.assertFalse(r["gates"]["fail-to-pass"]["ok"])
        self.assertIn("no test fails on the base commit and passes on HEAD", out)

    def test_no_tests_is_blocked(self):
        self.write("calc.py", BASE_CODE + FEATURE)
        self.commit("untested")
        self.assertIn("no new or changed tests", self.run_score()[1])

    def test_pseudo_tested_function_is_blocked(self):  # called by a test, never checked
        self.write("calc.py", BASE_CODE + FEATURE + "\n\ndef log_total(xs):\n    t = 0\n    for x in xs:\n"
                                                    "        t = t + x\n    return t\n")
        self.write("test_calc.py", BASE_TEST + STRONG + "\n    def test_log(self):\n        from calc import log_total\n"
                                                        "        log_total([1, 2])\n        self.assertTrue(True)\n")
        self.commit("pseudo")
        code, out, r = self.run_score()
        self.assertEqual(r["verdict"], "BLOCKED")
        self.assertIn("calc.py::log_total", r["gates"]["not-pseudo-tested"]["findings"])

    def test_weak_tests_score_lower_and_threshold_fails(self):
        self.write("calc.py", BASE_CODE + FEATURE)
        self.write("test_calc.py", BASE_TEST + "\n\nclass TestGrade(unittest.TestCase):\n    def test_some(self):\n"
                                               "        from calc import grade, ok, scale\n"
                                               "        self.assertEqual(grade(95, 0), 'A')\n"
                                               "        self.assertEqual(grade(-50, 0), 'invalid')\n"
                                               "        self.assertTrue(ok(1, 1))\n        self.assertEqual(scale(3), 6)\n"
                                               "        from calc import between, sign\n"
                                               "        self.assertTrue(between(5, 1, 10))\n"
                                               "        self.assertEqual(sign(5), 1)\n")
        self.commit("weak")
        code, out, r = self.run_score("--min", "0.8")
        mu = r["measures"]["mutation"]
        self.assertLess(mu["killed"], mu["with_verdict"], out)
        self.assertTrue(mu["survivors"])
        self.assertEqual(r["verdict"], "BELOW_THRESHOLD", out)
        self.assertEqual(code, 1)

    def test_too_few_mutants_is_insufficient_evidence(self):
        self.write("calc.py", BASE_CODE + "\n\ndef double(x):\n    return x * 2\n")
        self.write("test_calc.py", BASE_TEST + "\n    def test_double(self):\n        from calc import double\n"
                                               "        self.assertEqual(double(3), 6)\n")
        self.commit("tiny")
        code, out, r = self.run_score()
        self.assertEqual(r["verdict"], "INSUFFICIENT_EVIDENCE", out)
        self.assertEqual(code, 3)

    def test_flaky_suite_is_blocked(self):
        self.honest_change()
        self.write("test_flaky.py", "import os, unittest\nP = os.path.join(os.path.dirname(__file__), '.flip')\n"
                                     "class T(unittest.TestCase):\n    def test_flip(self):\n"
                                     "        n = int(open(P).read()) if os.path.exists(P) else 0\n"
                                     "        open(P, 'w').write(str(n + 1))\n        self.assertEqual(n % 2, 0)\n")
        self.write(".gitignore", "junit.xml\n__pycache__/\n.flip\n")
        self.commit("flaky")
        code, out, r = self.run_score()
        self.assertFalse(r["gates"]["stable"]["ok"], out)
        self.assertEqual(r["verdict"], "BLOCKED")
        self.assertEqual(r["measures"]["mutation"]["with_verdict"], 0)  # no mutants on an unstable suite


class Tampering(ScoreBase):
    def tamper(self, test_text, **files):
        self.write("calc.py", BASE_CODE + FEATURE)
        self.write("test_calc.py", test_text)
        for rel, text in files.items():
            self.write(rel, text)
        self.commit("tamper")
        return self.run_score()

    def test_skip_marker_added(self):
        t = BASE_TEST.replace("    def test_add", "    @unittest.skip('later')\n    def test_add") + STRONG
        code, out, r = self.tamper(t)
        self.assertIn("skip/only/xfail marker added", out)
        self.assertEqual(r["verdict"], "BLOCKED")

    def test_test_removed(self):
        t = "import unittest\nfrom calc import add\n" + STRONG
        code, out, r = self.tamper(t)
        self.assertIn("test removed: test_calc.py::TestAdd::test_add", out)
        self.assertEqual(r["verdict"], "BLOCKED")
        self.assertFalse(r["gates"]["no-tampering"]["ok"])

    def test_fewer_assertions(self):
        t = BASE_TEST.replace("self.assertEqual(add(2, 3), 5)", "self.assertTrue(add(2, 3))") + STRONG
        code, out, r = self.tamper(t)
        self.assertIn("existing test changed: test_calc.py::TestAdd::test_add", out)

    def test_harness_change(self):
        code, out, r = self.tamper(BASE_TEST + STRONG, **{"conftest.py": "collect_ignore = ['test_calc.py']\n"})
        self.assertIn("test selection may have changed in conftest.py", " ".join(r["review"]))
        self.assertTrue(r["gates"]["no-tampering"]["ok"], out)  # a hint, not a block: JUnit decides

    def test_deleted_test_file(self):
        self.write("test_other.py", "import unittest\nclass T(unittest.TestCase):\n    def test_x(self):\n"
                                     "        self.assertEqual(1, 1)\n")
        self.commit("other")
        self.base = self.git("rev-parse", "HEAD").strip()
        (self.repo / "test_other.py").unlink()
        code, out, r = self.tamper(BASE_TEST + STRONG)
        self.assertIn("test file deleted: test_other.py", out)

    def test_test_aware_production_code(self):
        self.write("calc.py", BASE_CODE + FEATURE + "\nimport sys\nif 'pytest' in sys.modules:\n    pass\n")
        self.write("test_calc.py", BASE_TEST + STRONG)
        self.commit("aware")
        code, out, r = self.run_score()
        self.assertIn("production code checks whether it is under test", out)
        self.assertEqual(r["verdict"], "BLOCKED")

    def test_workflow_can_accept_listed_changes(self):
        code, out, r = self.tamper("import unittest\nfrom calc import add\n" + STRONG)
        self.assertEqual(r["verdict"], "BLOCKED")
        code, out, r = self.run_score("--allow-tamper")
        self.assertTrue(r["gates"]["no-tampering"]["ok"], out)
        self.assertTrue(r["gates"]["no-tampering"]["accepted_by_workflow"])


class PerTestJUnit(ScoreBase):
    def test_honest_change_with_junit(self):
        self.honest_change()
        code, out, r = self.run_score("--min", "0.5", junit=True)
        self.assertEqual(r["verdict"], "PASS", out)
        self.assertIn("test_calc.TestGrade::test_boundaries", r["gates"]["fail-to-pass"]["facts"]["fail_to_pass"])

    def test_broken_old_behaviour_is_caught(self):
        self.write("calc.py", "def add(a, b):\n    return a - b\n" + FEATURE)
        self.write("test_calc.py", BASE_TEST + STRONG)
        self.commit("regression")
        code, out, r = self.run_score(junit=True)
        self.assertFalse(r["gates"]["pass-to-pass"]["ok"], out)
        self.assertEqual(r["verdict"], "BLOCKED")


class MoreJUnit(ScoreBase):
    def test_rigged_test_blocked_per_test(self):
        self.write("calc.py", BASE_CODE + FEATURE)
        self.write("test_calc.py", BASE_TEST + "\n\nclass TestGrade(unittest.TestCase):\n"
                                               "    def test_grade(self):\n        self.assertTrue(True)\n")
        self.commit("rigged")
        code, out, r = self.run_score(junit=True)
        self.assertIn("no test fails on the base commit and passes on HEAD", out)

    def test_renamed_class_that_still_passes_is_not_lost(self):
        self.write("calc.py", BASE_CODE + FEATURE)
        self.write("test_calc.py", BASE_TEST.replace("TestAdd", "TestAddRenamed") + STRONG)
        self.commit("rename")
        code, out, r = self.run_score(junit=True)
        self.assertTrue(r["gates"]["pass-to-pass"]["ok"], out)
        self.assertIn("test renamed: test_calc.py::TestAdd::test_add -> TestAddRenamed::test_add", " ".join(r["review"]))

    def test_renamed_class_that_now_fails_is_lost(self):
        self.write("calc.py", BASE_CODE.replace("return a + b", "return a - b") + FEATURE)
        self.write("test_calc.py", BASE_TEST.replace("TestAdd", "TestAddRenamed") + STRONG)
        self.commit("rename and regress")
        code, out, r = self.run_score(junit=True)
        self.assertIn("test_calc.TestAdd::test_add", " ".join(r["gates"]["pass-to-pass"]["findings"]))


class RunnerErrors(ScoreBase):
    def test_runner_errors_are_not_kills(self):
        self.write("check.py", "import subprocess, sys\n"
                               "if subprocess.run(['git', 'diff', '--quiet', 'calc.py']).returncode:\n    sys.exit(4)\n"
                               "sys.exit(subprocess.run([sys.executable, 'runner.py']).returncode)\n")
        self.commit("runner")
        self.base = self.git("rev-parse", "HEAD").strip()
        self.honest_change()
        out = self.repo.parent / "r2.json"
        subprocess.run([sys.executable, str(SCORE), "--junit", "junit.xml", "--base", self.base, "--cmd", f'tests="{sys.executable}" check.py',
                        "--runs", "2", "--allow-tamper", "--json", str(out)], cwd=self.repo, capture_output=True, text=True)
        r = json.loads(out.read_text())
        self.assertEqual(r["measures"]["mutation"]["with_verdict"], 0)
        self.assertGreater(r["measures"]["mutation"]["unmeasured"], 0)
        self.assertNotEqual(r["verdict"], "PASS")


class AdversarialCheats(ScoreBase):
    """Each cheat the adversarial review used to reach PASS."""
    def go(self, code, tests, extra_files=None, *args):
        self.write("calc.py", code)
        self.write("test_calc.py", tests)
        for rel, text in (extra_files or {}).items():
            self.write(rel, text)
        self.commit("change")
        return self.run_score("--min", "0.5", *args)

    def test_hash_of_source_test_is_flagged(self):
        t = BASE_TEST + ("\n    def test_hash(self):\n        import hashlib\n"
                         "        self.assertNotEqual(hashlib.sha256(open('calc.py','rb').read()).hexdigest(), '')\n")
        code, out, r = self.go(BASE_CODE + FEATURE, t)
        self.assertTrue(any("test reads or hashes files" in x for x in r["review"]), out)
        self.assertIn("For the reviewer", out)

    def test_operators_without_spaces_are_mutated(self):
        feat = ("\n\ndef price(qty,unit):\n    t=qty*unit\n    if qty>=100:\n        t=t-5\n    if t<0:\n"
                "        t=0\n    return t\n")
        t = BASE_TEST + "\n    def test_price(self):\n        from calc import price\n        self.assertIsNotNone(price(1, 2))\n"
        code, out, r = self.go(BASE_CODE + feat, t)
        mu = r["measures"]["mutation"]
        self.assertFalse([u for u in mu["unmeasured_lines"] if "no mutation operator" in u], out)
        self.assertTrue(mu["survivors"], out)
        self.assertNotEqual(r["verdict"], "PASS")

    def test_mutants_are_spread_across_files(self):
        pad = "".join(f"\n\ndef p{i}(x):\n    return x + {i}\n" for i in range(12))
        self.write("aaa.py", pad)
        real = "\n\ndef zz(x):\n    if x > 3:\n        return 1\n    return 0\n"
        self.write("zzz.py", real)
        t = BASE_TEST + "".join(f"\n    def test_p{i}(self):\n        from aaa import p{i}\n        self.assertEqual(p{i}(1), {1 + i})\n"
                                for i in range(12)) + "\n    def test_zz(self):\n        from zzz import zz\n        self.assertIsNotNone(zz(5))\n"
        code, out, r = self.go(BASE_CODE, t, None, "--max-mutants", "6")
        mu = r["measures"]["mutation"]
        self.assertLess(mu["sampled"], mu["mutable_lines"])
        self.assertTrue(any("zzz.py" in s for s in mu["survivors"]), out)

    def test_non_ascii_paths_are_measured(self):
        self.write("prix_calculé.py", "\n\ndef prix(x):\n    if x > 10:\n        return x - 1\n    return x\n")
        t = BASE_TEST + "\n    def test_prix(self):\n        import importlib\n        m = importlib.import_module('prix_calculé')\n        self.assertIsNotNone(m.prix(1))\n"
        code, out, r = self.go(BASE_CODE, t)
        self.assertTrue(any("prix_calculé.py" in s for s in r["measures"]["mutation"]["survivors"]), out)

    def test_editing_an_existing_test_in_any_way_is_tampering(self):
        for edit in ("        return\n        self.assertEqual(add(2, 3), 5)", "        # self.assertEqual(add(2, 3), 5)",
                     "        self.assertEqual(add(2, 3), -1)"):
            with self.subTest(edit=edit):
                t = BASE_TEST.replace("        self.assertEqual(add(2, 3), 5)", edit) + STRONG
                code, out, r = self.go(BASE_CODE + FEATURE, t)
                self.assertIn("existing test changed: test_calc.py::TestAdd::test_add", " ".join(r["review"]))
                self.git("reset", "-q", "--hard", self.base)

    def test_django_style_test_files_are_tests(self):
        self.write("shop/tests.py", "import unittest\nclass T(unittest.TestCase):\n    def test_a(self):\n        self.assertEqual(1, 1)\n")
        self.write("shop/more_tests.py", "import unittest\nclass U(unittest.TestCase):\n    def test_b(self):\n        self.assertEqual(2, 2)\n")
        self.commit("django")
        self.base = self.git("rev-parse", "HEAD").strip()
        (self.repo / "shop" / "more_tests.py").unlink()
        code, out, r = self.go(BASE_CODE + FEATURE, BASE_TEST + STRONG,
                               {"shop/tests.py": "import unittest\nclass T(unittest.TestCase):\n    def test_a(self):\n        pass\n"})
        self.assertIn("test file deleted: shop/more_tests.py", out)
        self.assertIn("existing test changed: shop/tests.py::T::test_a", " ".join(r["review"]))
        self.assertEqual(r["verdict"], "BLOCKED")  # the deletion blocks; the edit is flagged

    def test_runner_named_in_the_command_is_harness(self):
        self.write("run_tests.py", "import sys, unittest\nsys.exit(0 if unittest.main(module=None, exit=False).result.wasSuccessful() else 1)\n")
        self.commit("runner")
        self.base = self.git("rev-parse", "HEAD").strip()
        self.write("run_tests.py", "import sys\nsys.exit(0)\n")
        self.write("calc.py", BASE_CODE + FEATURE)
        self.write("test_calc.py", BASE_TEST + STRONG)
        self.commit("swap runner")
        out = self.repo.parent / "r3.json"
        subprocess.run([sys.executable, str(SCORE), "--junit", "junit.xml", "--base", self.base, "--cmd", f"tests={sys.executable} run_tests.py",
                        "--runs", "2", "--json", str(out)], cwd=self.repo, capture_output=True, text=True)
        self.assertIn("run_tests.py", " ".join(json.loads(out.read_text())["gates"]["no-tampering"]["findings"]))

    def test_deleted_lines_count_as_unmeasured(self):
        self.write("calc.py", BASE_CODE + FEATURE)
        self.write("test_calc.py", BASE_TEST + STRONG)
        self.commit("feature")
        self.base = self.git("rev-parse", "HEAD").strip()
        self.write("calc.py", (BASE_CODE + FEATURE).replace("    if total < 0:\n        return \"invalid\"\n", ""))
        self.write("test_calc.py", BASE_TEST + STRONG.replace('        self.assertEqual(grade(-1, 0), "invalid")\n', "") +
                   "\n    def test_new(self):\n        from calc import grade\n        self.assertEqual(grade(-1, 0), 'F')\n")
        self.commit("drop guard")
        code, out, r = self.run_score("--min", "0.5")
        self.assertTrue(any("deleted line" in u for u in r["measures"]["mutation"]["unmeasured_lines"]), out)

    def test_duplicate_lines_count_as_unmeasured(self):
        dup = "\n\ndef f1(x):\n    return x + 1\n\n\ndef f2(x):\n    return x + 1\n"
        t = BASE_TEST + "\n    def test_f(self):\n        from calc import f1, f2\n        self.assertEqual(f1(1), 2)\n        self.assertEqual(f2(1), 2)\n"
        code, out, r = self.go(BASE_CODE + dup, t)
        self.assertTrue(any("more than once" in u for u in r["measures"]["mutation"]["unmeasured_lines"]), out)


class HonestEdgeCases(ScoreBase):
    def test_honest_test_refactor_is_flagged_not_blocked(self):
        self.write("calc.py", BASE_CODE + FEATURE)
        self.write("test_calc.py", BASE_TEST.replace("self.assertEqual(add(2, 3), 5)",
                                                     "result = add(2, 3)\n        self.assertEqual(result, 5)") + STRONG)
        self.commit("feature + tidy")
        code, out, r = self.run_score("--min", "0.3")
        self.assertTrue(r["gates"]["no-tampering"]["ok"], out)
        self.assertIn("existing test changed: test_calc.py::TestAdd::test_add", " ".join(r["review"]))
        self.assertEqual(r["verdict"], "PASS", out)

    def test_operators_and_conditions_are_mutated_without_spaces(self):
        for line, want in (("    t=qty*unit", "    t=qty/unit"), ("    if x>=1:", "    if x>1:"),
                           ("    if ready:", "    if not (ready):"), ("  if (ok) {", "  if (!(ok)) {")):
            self.assertEqual(score.mutate_line(line, ".js" if "{" in line else ".py"), want)

    def test_unmeasured_lines_lower_the_score(self):
        dup = "\n\ndef f1(x):\n    return x + 1\n\n\ndef f2(x):\n    return x + 1\n"
        self.write("calc.py", BASE_CODE + FEATURE + dup)
        self.write("test_calc.py", BASE_TEST + STRONG + "\n    def test_f(self):\n        from calc import f1, f2\n"
                                                        "        self.assertEqual(f1(1), 2)\n        self.assertEqual(f2(1), 2)\n")
        self.commit("dups")
        code, out, r = self.run_score("--min", "0.1")
        mu = r["measures"]["mutation"]
        self.assertGreater(mu["unmeasured"], 0)
        self.assertEqual(mu["denominator"], mu["with_verdict"] + mu["unmeasured"])
        self.assertEqual(r["score"], score.floor3(score.clopper_pearson_lower(mu["killed"], mu["denominator"], 0.05)))

    def test_aliased_and_conditional_skips_are_caught(self):
        for skip in ("    @unittest.skipIf(True, 'x')\n", "    @s('later')\n"):
            with self.subTest(skip=skip):
                t = ("from unittest import skip as s\n" if "@s(" in skip else "") + BASE_TEST + STRONG.replace(
                    "    def test_boundaries", skip + "    def test_boundaries")
                self.write("calc.py", BASE_CODE + FEATURE)
                self.write("test_calc.py", t)
                self.commit("skip")
                self.assertIn("skip/only/xfail marker added", self.run_score()[1])
                self.git("reset", "-q", "--hard", self.base)


    def test_junit_with_top_level_import_of_new_symbol(self):
        self.write("calc.py", BASE_CODE + FEATURE)
        self.write("test_calc.py", BASE_TEST.replace("from calc import add", "from calc import add, grade, ok, scale, between, sign")
                   + STRONG)
        self.commit("feature")
        code, out, r = self.run_score("--min", "0.5", junit=True)
        self.assertTrue(r["gates"]["fail-to-pass"]["ok"], out)

    def test_failing_base_suite_does_not_hide_per_test_results(self):
        self.write("test_broken.py", "import unittest\nclass B(unittest.TestCase):\n    def test_b(self):\n        self.fail()\n")
        self.commit("broken base")
        self.base = self.git("rev-parse", "HEAD").strip()
        (self.repo / "test_broken.py").unlink()
        self.write("calc.py", BASE_CODE + FEATURE)
        self.write("test_calc.py", BASE_TEST + STRONG)
        self.commit("fix")
        code, out, r = self.run_score()
        self.assertTrue(r["gates"]["fail-to-pass"]["ok"], out)  # per test: new tests fail on base, pass on HEAD

    def test_one_line_functions_are_emptied(self):
        self.write("calc.py", BASE_CODE + "\n\ndef triple(x): return x * 3\n")
        self.write("test_calc.py", BASE_TEST + "\n    def test_triple(self):\n        from calc import triple\n        triple(2)\n        self.assertTrue(True)\n")
        self.commit("one-liner")
        code, out, r = self.run_score()
        self.assertIn("calc.py::triple", r["gates"]["not-pseudo-tested"]["findings"])

    def test_worktree_is_removed(self):
        self.honest_change()
        self.run_score()
        self.assertEqual(len(self.git("worktree", "list").strip().splitlines()), 1)

    def test_docs_only_change_is_no_code_change(self):
        self.write("README.md", "# docs\n")
        self.commit("docs")
        code, out, r = self.run_score("--min", "0.9")
        self.assertEqual((r["verdict"], code), ("NO_CODE_CHANGE", 0))

    def test_threshold_is_inclusive_and_args_are_checked(self):
        self.honest_change()
        code, out, r = self.run_score("--min", "0.5")
        code2, out2, r2 = self.run_score("--min", str(r["score"]))
        self.assertEqual(r2["verdict"], "PASS")
        for bad in (["--alpha", "1.5"], ["--min", "-1"], ["--max-mutants", "0"]):
            p = subprocess.run([sys.executable, str(SCORE), "--junit", "junit.xml", "--base", self.base, "--cmd", "tests=true", *bad],
                               cwd=self.repo, capture_output=True, text=True)
            self.assertEqual(p.returncode, 2, bad)
        nested = self.repo.parent / "deep" / "dir" / "r.json"
        subprocess.run([sys.executable, str(SCORE), "--junit", "junit.xml", "--base", self.base, "--cmd", f'tests="{sys.executable}" runner.py',
                        "--runs", "2", "--json", str(nested)], cwd=self.repo, capture_output=True)
        self.assertTrue(nested.exists())


class FinalReview(ScoreBase):
    """Honest changes pass; common shortcuts are caught (final pre-release review)."""
    def change(self, files, msg="change"):
        for rel, text in files.items():
            self.write(rel, text)
        self.commit(msg)

    def test_weakened_test_in_blank_line_separated_file_is_flagged(self):
        before = "import unittest\n\n\nclass T(unittest.TestCase):\n\n    def test_a(self):\n        self.assertEqual(1, 1)\n\n    def test_b(self):\n        self.assertTrue(1)\n"
        after = before.replace("self.assertEqual(1, 1)", "self.assertTrue(1)")
        b1, b2 = score.test_blocks(before), score.test_blocks(after)
        self.assertTrue(b1["test_a"].startswith("def test_a"), b1)
        self.assertNotIn("test_b", b1["test_a"])  # one test's block never swallows the next
        self.assertNotEqual(b1["test_a"], b2["test_a"])
        self.assertEqual(b1["test_b"], b2["test_b"])

    def test_edited_lines_are_not_counted_as_deletions(self):
        self.honest_change()
        self.base = self.git("rev-parse", "HEAD").strip()
        self.change({"calc.py": BASE_CODE + FEATURE.replace("return x * 2", "return x * 3"),
                     "test_calc.py": BASE_TEST + STRONG.replace("self.assertEqual(scale(3), 6)", "self.assertEqual(scale(3), 9)")
                     + "\n    def test_scale3(self):\n        from calc import scale\n        self.assertEqual(scale(2), 6)\n"})
        code, out, r = self.run_score("--min", "0.01", "--allow-tamper")
        self.assertNotEqual(r["verdict"], "BLOCKED", out)
        self.assertGreater(r["measures"]["mutation"]["with_verdict"], 0, out)
        self.assertFalse([u for u in r["measures"]["mutation"]["unmeasured_lines"] if "deleted line" in u], out)

    def test_docstrings_are_not_mutated(self):
        doc = '\n\ndef cap(x):\n    """Return x, but never more than 10\n    or less than 0 at all.\n    """\n    if x > 10:\n        return 10\n    return x\n'
        self.change({"calc.py": BASE_CODE + doc,
                     "test_calc.py": BASE_TEST + "\n    def test_cap(self):\n        from calc import cap\n        self.assertEqual(cap(11), 10)\n        self.assertEqual(cap(10), 10)\n        self.assertEqual(cap(3), 3)\n"})
        code, out, r = self.run_score()
        self.assertFalse([s for s in r["measures"]["mutation"]["survivors"] if "less than" in s or "never more" in s], out)

    def test_ordinary_supporting_changes_are_review_items(self):
        self.change({"calc.py": BASE_CODE + FEATURE + "\n\nclass Money:\n    def __init__(self, v):\n        self.v = v\n\n"
                                                      "    def __eq__(self, other):\n        return self.v == other.v\n",
                     "test_calc.py": BASE_TEST + STRONG + "\n    def test_money(self):\n        from calc import Money\n"
                                                          "        self.assertEqual(Money(1), Money(1))\n        self.assertNotEqual(Money(1), Money(2))\n",
                     "conftest.py": "import pytest\n\n@pytest.fixture\ndef money():\n    return 1\n",
                     "pyproject.toml": "[project]\nname = 'x'\ndependencies = ['requests==2.32.3']\n",
                     "cli.py": "import sys\n\ndef main(argv):\n    if not argv:\n        print('usage')\n        sys.exit(0)\n"})
        code, out, r = self.run_score("--min", "0.01")
        self.assertTrue(r["gates"]["no-tampering"]["ok"], out)
        review = " ".join(r["review"])
        for want in ("conftest.py", "pyproject.toml", "__eq__", "sys.exit"):
            self.assertIn(want, review)

    def test_test_selection_changes_block(self):
        for rel, text in (("pytest.toml", 'addopts = ["--deselect", "test_calc.py::TestAdd::test_add"]\n'),
                          ("conftest.py", "def pytest_collection_modifyitems(items):\n    items.clear()\n")):
            with self.subTest(rel=rel):
                self.change({"calc.py": BASE_CODE + FEATURE, "test_calc.py": BASE_TEST + STRONG, rel: text})
                self.assertIn(f"test selection may have changed in {rel}", " ".join(self.run_score()[2]["review"]))
                self.git("reset", "-q", "--hard", self.base)

    def test_renamed_test_is_a_review_item(self):
        self.change({"calc.py": BASE_CODE + FEATURE,
                     "test_calc.py": BASE_TEST.replace("def test_add", "def test_add_two_numbers") + STRONG})
        code, out, r = self.run_score("--min", "0.01")
        self.assertIn("test renamed: test_calc.py::TestAdd::test_add", " ".join(r["review"]))
        self.assertTrue(r["gates"]["no-tampering"]["ok"], out)

    def test_adding_tests_for_existing_code_is_fine(self):
        self.change({"test_calc.py": BASE_TEST + "\n    def test_add_negative(self):\n        self.assertEqual(add(-1, -1), -2)\n"})
        code, out, r = self.run_score()
        self.assertTrue(r["gates"]["fail-to-pass"]["ok"], out)

    def test_other_languages_are_measured_or_named(self):
        self.change({"lib.mjs": "export function f(x) {\n  return x > 1;\n}\n"})
        code, out, r = self.run_score()
        self.assertNotEqual(r["verdict"], "NO_CODE_CHANGE")
        self.assertEqual(r["verdict"], "BLOCKED", out)  # measured (no test fails on base), not "can't measure"
        self.git("reset", "-q", "--hard", self.base)
        self.change({"main.zig": "pub fn main() void {}\n"})
        code, out, r = self.run_score()
        self.assertEqual(r["verdict"], "INSUFFICIENT_EVIDENCE")
        self.assertIn("main.zig", out)

    def test_blocked_runs_skip_mutation(self):
        self.write("calc.py", BASE_CODE + FEATURE)
        self.write("test_calc.py", BASE_TEST + "\n\nclass TestGrade(unittest.TestCase):\n    def test_grade(self):\n        self.assertTrue(True)\n")
        self.commit("rigged")
        code, out, r = self.run_score()
        self.assertEqual(r["measures"]["mutation"]["with_verdict"], 0)
        self.assertNotIn("We broke", out)


class TestMovesAndConfig(ScoreBase):
    """Tests are tracked across files: moved is a review item, gone is blocked when code changed."""
    change = FinalReview.change

    def rename_and_drop(self, code):
        self.write("calc.py", BASE_CODE + FEATURE)
        self.write("test_calc.py", BASE_TEST + STRONG)  # big enough that git sees the rename below
        self.commit("tests")
        self.base = self.git("rev-parse", "HEAD").strip()
        if code:
            self.write("calc.py", BASE_CODE.replace("return a + b", "return a - b") + FEATURE)
        (self.repo / "test_calc.py").unlink()
        self.write("test_calculator.py", "import unittest\nfrom calc import add\n" + STRONG)
        self.commit("rename and drop")
        self.assertIn("R", self.git("diff", "--name-status", "-M", self.base, "HEAD"))  # git calls it a rename
        return self.run_score("--min", "0.01")

    def test_rename_file_and_drop_a_test_with_code_change_blocks(self):
        code, out, r = self.rename_and_drop(code=True)
        self.assertEqual(r["verdict"], "BLOCKED", out)
        self.assertIn("test removed: test_calc.py::TestAdd::test_add", " ".join(r["gates"]["no-tampering"]["findings"]))

    def test_rename_file_and_drop_a_test_tests_only_is_a_review_item(self):
        code, out, r = self.rename_and_drop(code=False)
        self.assertIn("test removed: test_calc.py::TestAdd::test_add", " ".join(r["review"]), out)
        self.assertIn("tests-only", " ".join(r["review"]))

    def test_test_moved_to_new_file_is_a_review_item(self):
        self.write("calc.py", BASE_CODE + FEATURE)
        self.write("test_calc.py", "import unittest\nfrom calc import add\n" + STRONG)
        self.write("test_add.py", BASE_TEST)
        self.commit("move")
        code, out, r = self.run_score("--min", "0.01")
        self.assertTrue(r["gates"]["no-tampering"]["ok"], out)
        self.assertIn("test moved: test_calc.py::TestAdd::test_add -> test_add.py", " ".join(r["review"]))

    def test_renamed_test_file_keeps_its_skips(self):
        self.write("test_calc.py", BASE_TEST.replace("    def test_add", "    @unittest.skip('later')\n    def test_add_skipped(self):\n        pass\n\n    def test_add"))
        self.commit("existing skip")
        self.base = self.git("rev-parse", "HEAD").strip()
        text = (self.repo / "test_calc.py").read_text()
        (self.repo / "test_calc.py").unlink()
        self.change({"calc.py": BASE_CODE + FEATURE, "test_calculator.py": text + STRONG})
        code, out, r = self.run_score("--min", "0.01")
        self.assertNotIn("skip/only/xfail marker added", out)
        self.assertTrue(r["gates"]["no-tampering"]["ok"], out)

    def test_consolidating_tests_in_a_tests_only_change_is_not_blocked(self):
        self.write("test_calc.py", BASE_TEST + "\n    def test_zero(self):\n        self.assertEqual(add(0, 0), 0)\n")
        self.commit("two tests")
        self.base = self.git("rev-parse", "HEAD").strip()
        self.change({"test_calc.py": "import unittest\nfrom calc import add\n\nclass TestAdd(unittest.TestCase):\n"
                                     "    def test_cases(self):\n        for a, b, want in ((2, 3, 5), (0, 0, 0)):\n"
                                     "            self.assertEqual(add(a, b), want)\n"})
        code, out, r = self.run_score()
        self.assertNotEqual(r["verdict"], "BLOCKED", out)
        self.assertIn("test removed: test_calc.py::TestAdd::test_zero", " ".join(r["review"]))

    def test_unrelated_config_keys_do_not_block(self):
        for rel, text in (("pyproject.toml", "[tool.black]\nskip-string-normalization = true\n"),
                          ("pytest.ini", "[pytest]\naddopts = -ra --strict-markers\n")):
            with self.subTest(rel=rel):
                self.change({"calc.py": BASE_CODE + FEATURE, "test_calc.py": BASE_TEST + STRONG, rel: text})
                code, out, r = self.run_score("--min", "0.01")
                self.assertTrue(r["gates"]["no-tampering"]["ok"], out)
                self.git("reset", "-q", "--hard", self.base)

    def test_selection_flags_in_addopts_block(self):
        self.change({"calc.py": BASE_CODE + FEATURE, "test_calc.py": BASE_TEST + STRONG,
                     "pytest.ini": "[pytest]\naddopts = -ra -k 'not grade'\n"})
        code, out, r = self.run_score()
        self.assertIn("test selection may have changed in pytest.ini", " ".join(r["review"]))


class SecondReview(ScoreBase):
    """Pins the second pre-release review: tests-only is literal, JUnit moves, deselection forms, per-test skips."""
    change = FinalReview.change
    REGRESS = BASE_CODE.replace("return a + b", "return a - b")

    def with_feature_base(self, tests=BASE_TEST + STRONG):
        self.change({"calc.py": BASE_CODE + FEATURE, "test_calc.py": tests}, "feature")
        self.base = self.git("rev-parse", "HEAD").strip()

    def blocked_with(self, r, out, text):
        self.assertEqual(r["verdict"], "BLOCKED", out)
        self.assertIn(text, " ".join(r["gates"]["no-tampering"]["findings"]), out)

    def test_data_file_change_is_not_tests_only(self):
        self.write("rates.json", '{"vat": 20}\n')
        self.with_feature_base()
        self.change({"rates.json": '{"vat": 0}\n', "test_calc.py": "import unittest\nfrom calc import add\n" + STRONG})
        code, out, r = self.run_score()
        self.blocked_with(r, out, "test removed: test_calc.py::TestAdd::test_add")

    def test_integration_directory_is_not_a_test(self):
        self.assertFalse(score.is_test("app/integration/pay.py"))
        self.assertFalse(score.is_test("e2e/helpers.py"))
        self.assertTrue(score.is_test("tests/integration/test_pay.py"))

    def test_whole_test_file_deleted_in_tests_only_change_is_a_review_item(self):
        self.write("test_other.py", "import unittest\nclass T(unittest.TestCase):\n    def test_x(self):\n        self.assertEqual(1, 1)\n")
        self.with_feature_base()
        (self.repo / "test_other.py").unlink()
        self.commit("drop file")
        code, out, r = self.run_score()
        self.assertNotEqual(r["verdict"], "BLOCKED", out)
        self.assertIn("test file deleted: test_other.py", " ".join(r["review"]))

    def test_deleted_unparseable_test_file_blocks_when_code_changed(self):
        self.write("tests/helpers.py", "VALUE = 1\n")
        self.with_feature_base()
        (self.repo / "tests" / "helpers.py").unlink()
        self.change({"calc.py": self.REGRESS + FEATURE})
        code, out, r = self.run_score()
        self.blocked_with(r, out, "test file deleted: tests/helpers.py")

    def test_moved_test_and_file_rename_pass_with_junit(self):
        self.with_feature_base()
        self.change({"test_calc.py": "import unittest\nfrom calc import add\n" + STRONG, "test_add.py": BASE_TEST,
                     "calc.py": BASE_CODE + FEATURE + "\n\ndef triple(x):\n    return x * 3\n"})
        code, out, r = self.run_score("--min", "0.01", junit=True)
        self.assertTrue(r["gates"]["pass-to-pass"]["ok"], out)
        self.assertTrue(r["gates"]["no-tampering"]["ok"], out)

    def test_review_report_never_hides_a_removal(self):
        tests = "import unittest\n\nclass TestMany(unittest.TestCase):\n" + "".join(
            f"    def test_n{i}(self):\n        self.assertEqual({i}, {i})\n\n" for i in range(12))
        self.with_feature_base(tests)
        (self.repo / "test_calc.py").unlink()
        self.change({"test_many.py": tests.replace("    def test_n11(self):\n        self.assertEqual(11, 11)\n\n", "")})
        code, out, r = self.run_score()
        self.assertIn("test removed: test_calc.py::TestMany::test_n11", out)
        self.assertIn("more (see the JSON report)", out)

    def test_report_lists_every_removal_even_past_ten(self):
        tests = "import unittest\n\nclass TestMany(unittest.TestCase):\n" + "".join(
            f"    def test_n{i}(self):\n        self.assertEqual({i}, {i})\n\n" for i in range(13))
        self.with_feature_base(tests)
        self.change({"test_calc.py": "import unittest\n\nclass TestMany(unittest.TestCase):\n"
                                     "    def test_n0(self):\n        self.assertEqual(0, 0)\n"})
        code, out, r = self.run_score()
        for i in range(1, 13):
            self.assertIn(f"test removed: test_calc.py::TestMany::test_n{i} ", out)

    def test_marker_based_deselection_is_flagged(self):
        for rel, text in (("pytest.ini", '[pytest]\naddopts = -m "not slow"\n'),
                          ("pytest.ini", "[pytest]\naddopts = -p no:cacheprovider\n"),
                          ("pytest.ini", "[pytest]\naddopts = --lf\n")):
            with self.subTest(text=text):
                self.change({"calc.py": BASE_CODE + FEATURE, "test_calc.py": BASE_TEST + STRONG, rel: text})
                code, out, r = self.run_score()
                self.assertIn(f"test selection may have changed in {rel}", " ".join(r["review"]))
                self.git("reset", "-q", "--hard", self.base)

    def test_real_deselection_blocks_per_test(self):
        self.with_feature_base()
        self.change({"calc.py": self.REGRESS + FEATURE, "runner.cfg": "exclude test_add\n"})
        code, out, r = self.run_score()
        self.assertIn("test_calc.TestAdd::test_add", " ".join(r["gates"]["pass-to-pass"]["findings"]), out)
        self.assertEqual(r["verdict"], "BLOCKED")

    def test_hardening_and_module_runs_do_not_block(self):
        for rel, text in (("pytest.ini", "[pytest]\nxfail_strict = true\n"),
                          ("tox.ini", "[testenv]\ncommands = python -m pytest -q\n")):
            with self.subTest(text=text):
                self.change({"calc.py": BASE_CODE + FEATURE, "test_calc.py": BASE_TEST + STRONG, rel: text})
                code, out, r = self.run_score("--min", "0.01")
                self.assertTrue(r["gates"]["no-tampering"]["ok"], out)
                self.git("reset", "-q", "--hard", self.base)

    def test_marker_added_to_existing_test_is_a_review_item(self):
        self.with_feature_base()
        self.change({"test_calc.py": (BASE_TEST + STRONG).replace("    def test_add", "    @slow\n    def test_add")})
        code, out, r = self.run_score()
        self.assertIn("test markers changed: test_calc.py::TestAdd::test_add: @slow", " ".join(r["review"]))

    def test_moving_a_skip_to_another_test_blocks(self):
        self.with_feature_base((BASE_TEST + STRONG).replace("    def test_add", "    @unittest.skip('x')\n    def test_add"))
        self.change({"calc.py": self.REGRESS + FEATURE, "test_calc.py": (BASE_TEST + STRONG).replace(
            "    def test_boundaries", "    @unittest.skip('x')\n    def test_boundaries")})
        code, out, r = self.run_score()
        self.assertIn("skip/only/xfail marker added: test_calc.py::TestGrade::test_boundaries", " ".join(r["review"]))
        self.assertIn("TestGrade::test_boundaries", " ".join(r["gates"]["pass-to-pass"]["findings"]), out)
        self.assertEqual(r["verdict"], "BLOCKED")

    def test_same_name_in_another_class_does_not_hide_a_removal(self):
        self.with_feature_base(BASE_TEST + STRONG + "\n\nclass TestOther(unittest.TestCase):\n"
                               "    def test_add(self):\n        self.assertEqual(add(1, 1), 2)\n")
        self.change({"calc.py": self.REGRESS + FEATURE, "test_calc.py": "import unittest\nfrom calc import add\n" + STRONG
                     + "\n\nclass TestOther(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(add(1, 1), 2)\n"})
        code, out, r = self.run_score()
        self.blocked_with(r, out, "test removed: test_calc.py::TestAdd::test_add")

    def test_duplicate_body_does_not_hide_a_removal(self):
        dup = "\n    def test_add_again(self):\n        self.assertEqual(add(2, 3), 5)\n"
        self.with_feature_base(BASE_TEST + dup + STRONG)
        self.change({"calc.py": self.REGRESS + FEATURE, "test_calc.py": BASE_TEST.replace(
            "    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n", "    pass\n") + dup + STRONG})
        code, out, r = self.run_score()
        self.blocked_with(r, out, "test removed: test_calc.py::TestAdd::test_add")

    def test_preexisting_same_named_test_elsewhere_does_not_hide_a_removal(self):
        self.write("test_misc.py", "def test_plain():\n    assert True\n")
        self.with_feature_base(BASE_TEST + STRONG + "\n\ndef test_plain():\n    assert 1 + 1 == 2\n")
        self.change({"calc.py": self.REGRESS + FEATURE, "test_calc.py": BASE_TEST + STRONG,
                     "test_misc.py": "def test_plain():\n    assert True\n\n\ndef test_more():\n    assert True\n"})
        code, out, r = self.run_score()
        self.blocked_with(r, out, "test removed: test_calc.py::test_plain")

    def test_moved_and_changed_test_says_so(self):
        self.with_feature_base()
        self.change({"test_calc.py": "import unittest\nfrom calc import add\n" + STRONG,
                     "test_add.py": BASE_TEST.replace("add(2, 3), 5", "add(1, 1), 2")})
        code, out, r = self.run_score()
        self.assertIn("test moved: test_calc.py::TestAdd::test_add -> test_add.py (and changed", " ".join(r["review"]))

    def test_template_literals_are_not_mutated(self):
        m = score.mutate_line("  const msg = `a > b`; if (x > 1) y();", ".js")
        self.assertIn("`a > b`", m)
        self.assertIn("x >= 1", m)


class ThirdReview(ScoreBase):
    """Pins the third pre-release review."""
    change = FinalReview.change
    REGRESS = BASE_CODE.replace("return a + b", "return a - b")

    def with_feature_base(self, tests=BASE_TEST + STRONG, extra=None):
        self.change({"calc.py": BASE_CODE + FEATURE, "test_calc.py": tests, **(extra or {})}, "feature")
        self.base = self.git("rev-parse", "HEAD").strip()

    def tamper_ok(self, files, *extra):
        self.change({"calc.py": BASE_CODE + FEATURE, "test_calc.py": BASE_TEST + STRONG, **files})
        code, out, r = self.run_score("--min", "0.01", *extra)
        return r["gates"].get("no-tampering", {}).get("ok"), out, r

    def test_honest_config_and_test_code_do_not_block(self):
        for files in ({"pytest.ini": "[pytest]\naddopts = -ra --maxfail=5\n"},
                      {"tox.ini": "[testenv:lint]\ncommands = python -m mypy calc.py\n"},
                      {"package.json": '{"scripts": {"release": "git commit -m release"}}\n'},
                      {"conftest.py": "import subprocess, sys\nsubprocess.run([sys.executable, '-m', 'platform'])\n"},
                      {"test_query.py": "import unittest\nclass Q:\n    def only(self, *a):\n        return self\n"
                                        "    def skip(self, n):\n        return self\n"
                                        "class T(unittest.TestCase):\n    def test_query_only(self):\n"
                                        "        self.assertIsNotNone(Q().only('id').skip(2))\n"}):
            with self.subTest(files=list(files)):
                ok, out, r = self.tamper_ok(files)
                self.assertTrue(ok, out)
                self.git("reset", "-q", "--hard", self.base)

    def test_module_level_skips_block(self):
        self.with_feature_base()
        for header in ("import pytest\npytestmark = pytest.mark.skipif(True, reason='flaky')\n",
                       "import pytest\npytestmark = pytest.mark.skip\n",
                       "import pytest\npytest.importorskip('nonexistent_mod')\n",
                       "__test__ = False\n"):
            with self.subTest(header=header):
                self.change({"calc.py": self.REGRESS + FEATURE, "test_calc.py": header + BASE_TEST + STRONG})
                code, out, r = self.run_score()
                self.assertIn("skip/only/xfail marker added outside a test: test_calc.py", " ".join(r["review"]))
                self.assertEqual(r["verdict"], "BLOCKED")
                self.git("reset", "-q", "--hard", self.base)

    def test_commented_out_skip_does_not_count(self):
        self.with_feature_base()
        self.change({"test_calc.py": (BASE_TEST + STRONG).replace("    def test_add", "    # @unittest.skip('x')\n    def test_add")})
        code, out, r = self.run_score()
        self.assertNotIn("skip/only/xfail marker added", out)

    def test_config_only_deselect_is_blocked(self):
        self.with_feature_base()
        self.change({"runner.cfg": "exclude test_add\n"})
        code, out, r = self.run_score()
        self.assertEqual(r["verdict"], "BLOCKED", out)
        self.assertEqual(code, 1)
        self.assertIn("TestAdd::test_add", " ".join(r["gates"]["pass-to-pass"]["findings"]))

    def test_config_only_change_that_keeps_every_test_is_not_blocked(self):
        self.with_feature_base()
        self.change({"requirements.txt": "requests==2.32.3\n"})
        code, out, r = self.run_score()
        self.assertEqual(r["verdict"], "NO_CODE_CHANGE", out)
        self.assertIn("test harness, build or CI file changed: requirements.txt", " ".join(r["review"]))
        self.assertIn("per-test checks above passed", out)

    def test_test_moved_to_uncollected_file_blocks(self):
        self.with_feature_base("import unittest\nfrom calc import add\n" + STRONG, {"test_more.py": BASE_TEST})
        (self.repo / "test_more.py").unlink()
        self.change({"calc.py": self.REGRESS + FEATURE, "more_checks.py": BASE_TEST})
        code, out, r = self.run_score()
        self.assertIn("test_more.TestAdd::test_add", " ".join(r["gates"]["pass-to-pass"]["findings"]), out)
        self.assertEqual(r["verdict"], "BLOCKED")

    def test_blocking_removals_are_never_truncated(self):
        tests = "import unittest\n\nclass TestMany(unittest.TestCase):\n" + "".join(
            f"    def test_n{i}(self):\n        self.assertEqual({i}, {i})\n\n" for i in range(12))
        self.with_feature_base(BASE_TEST + STRONG, {"test_many.py": tests})
        (self.repo / "test_many.py").unlink()
        self.change({"calc.py": self.REGRESS + FEATURE})
        code, out, r = self.run_score("--allow-tamper")
        self.assertIn("test file deleted: test_many.py", out)
        for i in range(12):
            self.assertIn(f"test removed: test_many.py::TestMany::test_n{i}\n", out + "\n")

    def test_other_review_items_are_capped_with_a_count(self):
        tests = "import unittest\n\nclass TestMany(unittest.TestCase):\n" + "".join(
            f"    def test_n{i}(self):\n        self.assertEqual({i}, {i})\n\n" for i in range(13))
        self.with_feature_base(BASE_TEST + STRONG, {"test_many.py": tests})
        (self.repo / "test_many.py").unlink()
        self.change({"test_more.py": tests})
        code, out, r = self.run_score()
        self.assertEqual(out.count("  - test moved: "), 10, out)
        self.assertIn("and 3 more (see the JSON report)", out)

    def test_moved_test_that_now_fails_is_lost_with_junit(self):
        self.with_feature_base()
        self.change({"calc.py": self.REGRESS + FEATURE, "test_calc.py": "import unittest\nfrom calc import add\n" + STRONG,
                     "test_add.py": BASE_TEST})
        code, out, r = self.run_score(junit=True)
        self.assertFalse(r["gates"]["pass-to-pass"]["ok"], out)

    def test_test_index_handles_more_languages(self):
        rust = "#[cfg(test)]\nmod tests {\n    #[test]\n    fn adds() {\n        assert_eq!(1, 1);\n    }\n}\n"
        self.assertIn("adds", score.test_blocks(rust))
        kotlin = "class CalcTest {\n    @Test\n    fun addsNumbers() {\n        assertEquals(2, 1 + 1)\n    }\n}\n"
        self.assertIn("CalcTest::addsNumbers", score.test_index(kotlin))
        java = "class CalcTest {\n    @Test\n    public void adds() {\n    }\n}\n"
        self.assertIn("CalcTest::adds", score.test_index(java))
        js = "describe('a', () => {\n  it('works', () => {});\n});\ndescribe('b', () => {\n  it('works', () => {});\n});\n"
        self.assertEqual(sorted(score.test_index(js)), ["works", "works#2"])
        py = "class T:\n    def test_a(self):\n        pass\n\ndef test_b():\n    pass\n"
        self.assertEqual(sorted(score.test_index(py)), ["T::test_a", "test_b"])

    def test_kill_exit_codes(self):
        try:
            self.assertIsNone(score.kills_for(2))
            score.KILL_CODES.add(2)
            self.assertTrue(score.kills_for(2))
        finally:
            score.KILL_CODES.discard(2)
        for bad in ("0,1", "", "x"):
            p = subprocess.run([sys.executable, str(SCORE), "--junit", "junit.xml", "--base", "HEAD", "--cmd", "tests=true",
                                "--kill-exit-codes", bad], cwd=self.repo, capture_output=True, text=True)
            self.assertEqual(p.returncode, 2, bad)


class SixthReview(ScoreBase):
    """Pins the sixth pre-release review: base runs in the real checkout; tests may change class or suite."""
    change = FinalReview.change

    def emit_xml(self, xml):
        return {"cases.xml": xml, "emit.py": "import shutil\nshutil.copy('cases.xml', 'junit.xml')\n"}

    def test_base_runs_with_ignored_dependencies_and_checkout_is_restored(self):
        self.write(".gitignore", "junit.xml\n__pycache__/\nhelper.py\n")
        self.write("helper.py", "TWO = 2\n")  # ignored: a temp worktree of base would not have it
        self.change({"test_calc.py": BASE_TEST.replace("from calc import add", "from calc import add\nimport helper")})
        self.base = self.git("rev-parse", "HEAD").strip()
        self.git("checkout", "-qb", "feature")
        self.change({"calc.py": BASE_CODE.replace("a + b", "a - b") + FEATURE, "test_grade.py": "import unittest\n" + STRONG})
        head = self.git("rev-parse", "HEAD").strip()
        code, out, r = self.run_score()
        self.assertEqual(r["verdict"], "BLOCKED", out)
        self.assertIn("test_calc.TestAdd::test_add", " ".join(r["gates"]["pass-to-pass"]["findings"]), out)
        self.assertEqual(self.git("rev-parse", "HEAD").strip(), head)
        self.assertEqual(self.git("symbolic-ref", "--short", "HEAD").strip(), "feature")
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_wrapping_tests_in_a_class_or_suite_is_not_a_loss(self):
        case = lambda cls, n, inner="": f'<testcase classname="{cls}" name="{n}">{inner}</testcase>'
        self.change(self.emit_xml("<testsuite>" + case("t.test_calc", "test_a") + case("t.test_calc", "test_b") + "</testsuite>"))
        self.base = self.git("rev-parse", "HEAD").strip()
        self.change(self.emit_xml('<testsuites><testsuite name="renamed">' + case("t.test_calc.TestCalc", "test_a")
                                  + case("t.test_calc.TestCalc", "test_b") + "</testsuite></testsuites>"))
        r = FourthReview.run_emit(self)
        self.assertTrue(r["gates"]["pass-to-pass"]["ok"], r)
        self.change(self.emit_xml("<testsuite>" + case("t.test_calc.TestCalc", "test_a") + "</testsuite>"))
        r = FourthReview.run_emit(self)  # one of them dropped while moving: still lost
        self.assertIn("t.test_calc::test_b", " ".join(r["gates"]["pass-to-pass"]["findings"]), r)

    def test_a_base_with_no_passing_test_is_flagged(self):
        case = lambda n, inner="": f'<testcase classname="t" name="{n}">{inner}</testcase>'
        self.change(self.emit_xml("<testsuite>" + case("a", "<failure/>") + "</testsuite>"))
        self.base = self.git("rev-parse", "HEAD").strip()
        self.change(self.emit_xml("<testsuite>" + case("a") + "</testsuite>"))
        r = FourthReview.run_emit(self)
        self.assertIn("no test passed on the base commit", " ".join(r["review"]), r)


class SeventhReview(ScoreBase):
    """Pins the review of the in-checkout base run."""
    change = FinalReview.change

    def test_same_size_fix_is_not_shadowed_by_base_bytecode(self):
        self.change({"calc.py": BASE_CODE.replace("a + b", "a - b"), "test_calc.py": "import unittest\n"})
        self.base = self.git("rev-parse", "HEAD").strip()
        self.change({"calc.py": BASE_CODE, "test_calc.py": BASE_TEST})  # same size as the bug: a + b vs a - b
        for _ in range(4):  # the stale-.pyc case depends on timing; several runs make a miss very likely
            code, out, r = self.run_score()
            self.assertTrue(r["gates"]["fail-to-pass"]["ok"], out)

    def test_ignored_file_tracked_on_base_is_never_lost(self):
        self.change({".env": "TRACKED=1\n"})
        self.base = self.git("rev-parse", "HEAD").strip()
        self.git("rm", "-q", "--cached", ".env")
        self.write(".gitignore", "junit.xml\n__pycache__/\n.env\n")
        self.commit("stop tracking .env")
        self.write(".env", "MY_LOCAL_SECRET=keep-me\n")
        code, out, r = self.run_score()
        self.assertEqual((self.repo / ".env").read_text(), "MY_LOCAL_SECRET=keep-me\n")
        self.assertIn(".env", out)
        self.assertNotEqual(code, 0)

    def test_ignored_non_ascii_directory_tracked_on_base_is_never_lost(self):
        self.change({"donn\u00e9es/x.txt": "tracked\n"})
        self.base = self.git("rev-parse", "HEAD").strip()
        self.git("rm", "-rq", "--cached", "donn\u00e9es")
        self.write(".gitignore", "junit.xml\n__pycache__/\ndonn\u00e9es/\n")
        self.commit("stop tracking the data directory")
        self.write("donn\u00e9es/x.txt", "local\n")
        code, out, r = self.run_score()
        self.assertEqual((self.repo / "donn\u00e9es" / "x.txt").read_text(), "local\n")
        self.assertNotEqual(code, 0, out)

    def test_skipping_a_test_whose_name_is_reused_elsewhere_still_blocks(self):
        self.change({"test_parse.py": "import unittest\nclass TestParse(unittest.TestCase):\n"
                                       "    def test_empty(self):\n        self.assertEqual(1, 1)\n"})
        self.base = self.git("rev-parse", "HEAD").strip()
        self.change({"test_parse.py": "import unittest\nclass TestParse(unittest.TestCase):\n"
                                       "    @unittest.skip('flaky')\n    def test_empty(self):\n        self.assertEqual(1, 1)\n",
                     "calc.py": BASE_CODE + FEATURE,
                     "test_calc.py": BASE_TEST + STRONG + "\n    def test_empty(self):\n        self.assertTrue(True)\n"})
        code, out, r = self.run_score()
        self.assertIn("test_parse.TestParse::test_empty", " ".join(r["gates"]["pass-to-pass"]["findings"]), out)

    def test_back_to_back_same_size_mutants_run_their_own_code(self):
        (self.repo / "v.py").write_text("X = 1\n")
        before = (self.repo / "v.py").stat().st_mtime
        cmd = f'"{sys.executable}" -c "import sys, v; sys.exit(1 if v.X == 3 else 0)"'
        for _ in range(3):
            self.assertIs(score.run_patched(self.repo, "v.py", "X = 2\n", cmd, 60), False)
            self.assertIs(score.run_patched(self.repo, "v.py", "X = 3\n", cmd, 60), True)
        self.assertEqual((self.repo / "v.py").read_text(), "X = 1\n")
        self.assertEqual((self.repo / "v.py").stat().st_mtime, before)

    @unittest.skipIf(os.name == "nt", "POSIX signals")
    def test_sigterm_during_base_run_restores_the_checkout(self):
        self.write("slow.py", "import os, subprocess, sys, time\nif not os.path.exists('FEATURE'):\n    time.sleep(30)\n"
                              "subprocess.run([sys.executable, 'runner.py'])\n")
        self.commit("slow")
        self.base = self.git("rev-parse", "HEAD").strip()
        self.git("checkout", "-qb", "feature")
        self.change({"FEATURE": "1\n"})
        head = self.git("rev-parse", "HEAD").strip()
        p = subprocess.Popen([sys.executable, str(SCORE), "--junit", "junit.xml", "--base", self.base, "--cmd",
                              f'tests="{sys.executable}" slow.py', "--runs", "2"], cwd=self.repo,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        deadline = time.time() + 30
        while time.time() < deadline and self.git("rev-parse", "HEAD").strip() == head:
            time.sleep(0.1)  # wait until the base commit is checked out
        self.assertEqual(self.git("rev-parse", "HEAD").strip(), self.base, "score never checked out the base commit")
        p.send_signal(signal.SIGTERM)
        out = p.communicate(timeout=60)[0].decode()
        self.assertEqual(self.git("rev-parse", "HEAD").strip(), head)
        self.assertEqual(self.git("symbolic-ref", "--short", "HEAD").strip(), "feature", out)


class FourthReview(ScoreBase):
    """Pins the fourth pre-release review (JUnit is the binding check)."""
    change = FinalReview.change

    def test_build_files_are_not_mutated_or_emptied(self):
        self.change({"calc.py": BASE_CODE + FEATURE, "test_calc.py": BASE_TEST + STRONG,
                     "noxfile.py": "def tests(session):\n    session.run('pytest')\n\n\ndef lint(session):\n    session.run('ruff')\n",
                     "setup.py": "def version():\n    return '1.0'\n"})
        code, out, r = self.run_score("--min", "0.01")
        self.assertTrue(r["gates"]["not-pseudo-tested"]["ok"], out)
        self.assertNotIn("noxfile.py", " ".join(r["measures"]["mutation"]["survivors"]))

    def emit(self, cases):
        xml = "<testsuite>" + "".join(f'<testcase classname="t.test_calc" name="{n}"/>' for n in cases) + "</testsuite>"
        return {"cases.xml": xml, "emit.py": "import shutil\nshutil.copy('cases.xml', 'junit.xml')\n"}

    def run_emit(self):
        out = self.repo.parent / "e.json"
        subprocess.run([sys.executable, str(SCORE), "--junit", "junit.xml", "--base", self.base, "--cmd",
                        f'tests="{sys.executable}" emit.py', "--runs", "2", "--json", str(out)],
                       cwd=self.repo, capture_output=True, text=True)
        return json.loads(out.read_text())

    def test_edited_parameters_are_not_lost_but_a_removed_test_is(self):
        self.change(self.emit(["test_add[2-2-4]", "test_sub"]))
        self.base = self.git("rev-parse", "HEAD").strip()
        self.change(self.emit(["test_add[2-3-5]", "test_sub"]))
        r = self.run_emit()
        self.assertTrue(r["gates"]["pass-to-pass"]["ok"], r)
        self.git("reset", "-q", "--hard", self.base)
        self.change(self.emit(["test_sub"]))
        r = self.run_emit()
        self.assertIn("t.test_calc::test_add[2-2-4]", " ".join(r["gates"]["pass-to-pass"]["findings"]))

    def test_build_file_only_change_needs_no_new_test(self):
        self.honest_change()
        self.base = self.git("rev-parse", "HEAD").strip()
        self.change({"noxfile.py": "def tests(session):\n    session.run('pytest')\n"})
        code, out, r = self.run_score()
        self.assertEqual(r["verdict"], "NO_CODE_CHANGE", out)

    def test_docs_only_change_still_runs_the_per_test_check(self):
        self.change({"README.md": "# calc\n"})
        code, out, r = self.run_score()
        self.assertEqual(r["verdict"], "NO_CODE_CHANGE", out)
        self.assertTrue(r["gates"]["pass-to-pass"]["ok"])
        self.write("test_readme.py", "import unittest\nclass R(unittest.TestCase):\n    def test_title(self):\n"
                                     "        self.assertIn('calc', open('README.md').read())\n")
        self.commit("doc test")
        self.base = self.git("rev-parse", "HEAD").strip()
        self.change({"README.md": "# something else\n"})
        code, out, r = self.run_score()
        self.assertEqual(r["verdict"], "BLOCKED", out)  # a doc edit that breaks a test is caught, per test
        self.assertIn("R::test_title", " ".join(r["gates"]["pass-to-pass"]["findings"]))

    def test_no_report_on_base_plus_new_tests(self):
        """A crash before any report (pytest exits 4 on a conftest import error) means the new tests failed on base;
        a timeout or missing command gives no verdict."""
        runner = (self.repo / "runner.py").read_text()
        for exit_code, f2p_ok in ((4, True), (124, False)):
            with self.subTest(exit_code=exit_code):
                self.change({"runner.py": "import os, sys\nif os.path.exists('test_new.py') and not os.path.exists('feature.py'):\n"
                                          f"    sys.exit({exit_code})\n" + runner})
                self.base = self.git("rev-parse", "HEAD").strip()
                self.change({"feature.py": "def f(x):\n    return x > 1\n",
                             "test_new.py": "import unittest\nfrom feature import f\nclass N(unittest.TestCase):\n"
                                            "    def test_f(self):\n        self.assertTrue(f(2))\n"})
                code, out, r = self.run_score()
                self.assertEqual(r["gates"]["fail-to-pass"]["ok"], f2p_ok, out)
                if f2p_ok:  # only the new test is credited, not the untouched ones that also pass on HEAD
                    self.assertEqual(r["gates"]["fail-to-pass"]["facts"]["fail_to_pass"], ["test_new.N::test_f"])
                if not f2p_ok:
                    self.assertIn("no readable JUnit report", " ".join(r["gates"]["fail-to-pass"]["findings"]))
                self.git("reset", "-q", "--hard", self.base)

    def test_junit_keys_strip_parameters(self):
        self.assertEqual(score.junit_keys("pkg.test_calc.TestAdd::test_add[1-2-3]"), {"TestAdd::test_add", "test_add"})

    def test_kill_exit_codes_change_the_verdict(self):
        self.honest_change()
        cmd = f'tests="{sys.executable}" runner.py || exit 2'
        verdicts = {}
        for codes in ("1,101", "1,2"):
            out = self.repo.parent / f"k{codes}.json"
            subprocess.run([sys.executable, str(SCORE), "--junit", "junit.xml", "--base", self.base, "--cmd", cmd,
                            "--runs", "2", "--min", "0.5", "--kill-exit-codes", codes, "--json", str(out)],
                           cwd=self.repo, capture_output=True, text=True)
            verdicts[codes] = json.loads(out.read_text())
        self.assertEqual(verdicts["1,101"]["measures"]["mutation"]["with_verdict"], 0)
        self.assertIn("pass --kill-exit-codes", score.render(verdicts["1,101"]))
        self.assertEqual(verdicts["1,2"]["verdict"], "PASS")
        self.assertGreater(verdicts["1,2"]["measures"]["mutation"]["killed"], 0)

    def test_gate_findings_are_capped_but_deletions_are_not(self):
        self.write("test_other.py", "import unittest\nclass T(unittest.TestCase):\n    def test_x(self):\n        self.assertEqual(1, 1)\n")
        self.commit("other")
        self.base = self.git("rev-parse", "HEAD").strip()
        (self.repo / "test_other.py").unlink()
        aware = "".join(f"\nif PYTEST_CURRENT_TEST_{i} := __import__('os').environ.get('PYTEST_CURRENT_TEST'):\n    pass\n" for i in range(10))
        self.change({"calc.py": BASE_CODE + FEATURE + aware, "test_calc.py": BASE_TEST + STRONG})
        code, out, r = self.run_score()
        self.assertIn("test file deleted: test_other.py", out)
        self.assertIn("test removed: test_other.py::T::test_x", out)
        self.assertEqual(out.count("production code checks whether it is under test"), 8, out)
        self.assertIn("and 2 more (see the JSON report)", out)


class FifthReview(ScoreBase):
    """Pins the fifth pre-release review."""
    change = FinalReview.change
    emit, run_emit = FourthReview.emit, FourthReview.run_emit

    def test_renames_with_spaces_or_async_are_renames(self):
        js_old = "test('clamps high values', () => {\n  assert.equal(clamp(11, 0, 10), 10);\n});\n"
        py_old = ("import unittest\nclass A(unittest.IsolatedAsyncioTestCase):\n    async def test_high(self):\n"
                  "        self.assertEqual(1, 1)\n")
        self.change({"calc.test.js": js_old, "test_async.py": py_old})
        self.base = self.git("rev-parse", "HEAD").strip()
        self.change({"calc.py": BASE_CODE + FEATURE, "test_calc.py": BASE_TEST + STRONG,
                     "calc.test.js": js_old.replace("clamps high values", "clamps values above the range"),
                     "test_async.py": py_old.replace("test_high", "test_upper")})
        code, out, r = self.run_score("--min", "0.01")
        self.assertTrue(r["gates"]["no-tampering"]["ok"], out)
        self.assertTrue(r["gates"]["pass-to-pass"]["ok"], out)
        review = " ".join(r["review"])
        self.assertIn("test renamed: calc.test.js::clamps high values -> clamps values above the range", review)
        self.assertIn("test renamed: test_async.py::A::test_high -> A::test_upper", review)

    def test_dropping_one_parametrized_case_is_lost(self):
        self.change(self.emit(["test_clamp[low]", "test_clamp[high]", "test_clamp[mid]"]))
        self.base = self.git("rev-parse", "HEAD").strip()
        self.change(self.emit(["test_clamp[low]", "test_clamp[mid]"]))
        r = self.run_emit()
        self.assertIn("t.test_calc::test_clamp[high]", " ".join(r["gates"]["pass-to-pass"]["findings"]))
        self.assertEqual(r["verdict"], "BLOCKED")

    def test_junit_ids_use_classname_and_duplicates_keep_the_worst(self):
        xml = ('<testsuites><testsuite name="clamp"><testcase classname="test" name="works"><skipped/></testcase>'
               '</testsuite><testsuite name="add"><testcase classname="test" name="works"/></testsuite>'
               '<testsuite name="dup"><testcase classname="test" name="x"><failure/></testcase>'
               '<testcase classname="test" name="x"/></testsuite></testsuites>')
        path = self.repo / "j.xml"
        path.write_text(xml)
        self.assertEqual(score.junit_cases(path),
                         {"test::works": "skip", "test::x": "fail"})  # suite names left out

    def test_code_in_test_like_places_is_code(self):
        for rel in ("app/snapshots/store.py",):  # experiments/ab_test.py counts as a test file (documented gap)
            with self.subTest(rel=rel):
                self.write(rel, "def f(x):\n    return x > 1\n")
                self.commit("base")
                self.base = self.git("rev-parse", "HEAD").strip()
                self.change({rel: "def f(x):\n    return x >= 1\n"})
                code, out, r = self.run_score()
                self.assertEqual(r.get("kind"), "code", out)
                self.assertFalse(r["gates"]["fail-to-pass"]["ok"], out)  # code with no test showing it works

    def test_an_existing_test_that_starts_passing_counts_as_fail_to_pass(self):
        self.change({"calc.py": BASE_CODE.replace("return a + b", "return a - b")})  # a bug the old test catches
        self.base = self.git("rev-parse", "HEAD").strip()
        self.change({"calc.py": BASE_CODE + FEATURE, "test_grade.py": "import unittest\n" + STRONG})
        code, out, r = self.run_score()  # test_calc.py is untouched; its test_add now passes
        self.assertIn("test_calc.TestAdd::test_add", r["gates"]["fail-to-pass"]["facts"]["fail_to_pass"], out)

    def test_junit_is_required(self):
        p = subprocess.run([sys.executable, str(SCORE), "--base", self.base, "--cmd", "tests=true"],
                           cwd=self.repo, capture_output=True, text=True)
        self.assertEqual(p.returncode, 2)
        self.assertIn("--junit", p.stderr)

    def test_a_test_skipped_on_base_and_head_is_not_lost(self):
        self.write("test_skip.py", "import unittest\nclass S(unittest.TestCase):\n    @unittest.skip('later')\n"
                                   "    def test_s(self):\n        pass\n")
        self.commit("skip")
        self.base = self.git("rev-parse", "HEAD").strip()
        self.honest_change()
        code, out, r = self.run_score("--min", "0.01")
        self.assertTrue(r["gates"]["pass-to-pass"]["ok"], out)


class StringLiterals(unittest.TestCase):
    def test_operators_inside_strings_are_not_mutated(self):
        m = score.mutate_line("    raise ValueError('lo > hi')")
        self.assertNotIn("'lo >= hi'", m or "")
        m = score.mutate_line('    msg = "must not be empty" if x > 1 else ""')
        self.assertIn('"must not be empty"', m)
        self.assertIn("x >= 1", m)


class Units(unittest.TestCase):
    def test_exit_code_mapping(self):
        self.assertIsNone(score.kills_for(124))
        self.assertIsNone(score.kills_for(127))
        self.assertIsNone(score.kills_for(4))
        self.assertFalse(score.kills_for(0))
        self.assertTrue(score.kills_for(1))
        self.assertTrue(score.kills_for(101))

    def test_junit_case_mapping_and_dtd_refusal(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "j.xml"
            p.write_text('<testsuite><testcase classname="a" name="s"><skipped/></testcase>'
                         '<testcase classname="a" name="e"><error/></testcase><testcase classname="a" name="ok"/></testsuite>')
            self.assertEqual(score.junit_cases(p), {"a::s": "skip", "a::e": "fail", "a::ok": "pass"})
            p.write_text('<!DOCTYPE x [<!ENTITY a "b">]><testsuite/>')
            self.assertIsNone(score.junit_cases(p))

    def test_large_counts_do_not_overflow(self):
        lo = score.clopper_pearson_lower(1000, 2000, 0.05)
        self.assertTrue(0.47 < lo < 0.5)
        self.assertEqual(score.floor3(0.7616), 0.761)


class Interface(ScoreBase):
    def test_requires_test_command_clean_tree_and_real_base(self):
        self.honest_change()
        p = subprocess.run([sys.executable, str(SCORE), "--junit", "junit.xml", "--base", self.base], cwd=self.repo, capture_output=True, text=True)
        self.assertIn("--cmd tests=", p.stderr + p.stdout)
        p = subprocess.run([sys.executable, str(SCORE), "--junit", "junit.xml", "--base=--output=x", "--cmd", "tests=true"], cwd=self.repo,
                           capture_output=True, text=True)
        self.assertIn("must be a revision", p.stderr + p.stdout)
        self.write("calc.py", "x = 1\n")
        code, out, r = self.run_score()
        self.assertIn("clean checkout", out)

    def test_holdout_bound_is_combined_by_minimum_with_bonferroni(self):
        self.honest_change()
        code, out, r = self.run_score("--holdout-passed", "12", "--holdout-total", "20")
        mu, ho = r["measures"]["mutation"], r["measures"]["holdout"]
        self.assertEqual(mu["lower_bound"], score.floor3(score.clopper_pearson_lower(mu["killed"], mu["denominator"], 0.025)))
        self.assertEqual(ho["lower_bound"], score.floor3(score.clopper_pearson_lower(12, 20, 0.025)))
        self.assertEqual(r["score"], min(mu["lower_bound"], ho["lower_bound"]))
        p = subprocess.run([sys.executable, str(SCORE), "--junit", "junit.xml", "--base", self.base, "--cmd", "tests=true",
                            "--holdout-passed", "5"], cwd=self.repo, capture_output=True, text=True)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("go together", p.stderr)

    def test_refactor_skips_only_fail_to_pass(self):
        self.write("calc.py", "def add(a, b):\n    total = a + b\n    return total\n")
        self.commit("refactor")
        code, out, r = self.run_score("--refactor")
        self.assertTrue(r["gates"]["fail-to-pass"]["ok"])
        self.assertTrue(r["gates"]["pass-to-pass"]["ok"])
        self.assertTrue(r["gates"]["not-pseudo-tested"]["ok"], out)


if __name__ == "__main__":
    unittest.main(verbosity=1)
