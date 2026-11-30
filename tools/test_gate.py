"""Tests for plugins/agentjig/skills/production-gates/scripts/gate.py. Stdlib only (needs git). Run: python tools/test_gate.py"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

# CI runners have no git identity; the tools write notes and commits
for _k, _v in (("GIT_AUTHOR_NAME", "t"), ("GIT_AUTHOR_EMAIL", "t@t"), ("GIT_COMMITTER_NAME", "t"), ("GIT_COMMITTER_EMAIL", "t@t")):
    os.environ.setdefault(_k, _v)
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GATE = ROOT / "plugins" / "agentjig" / "skills" / "production-gates" / "scripts" / "gate.py"
STOP_JS = ROOT / "plugins" / "agentjig" / "hooks" / "stop-gate.js"

CODE = "def pay(amount):\n    if amount <= 0:\n        raise ValueError('amount')\n    return amount\n"
TEST = ("import unittest\nfrom app import pay\n\nclass T(unittest.TestCase):\n"
        "    def test_req_1_rejects_zero(self):  # REQ-1\n        self.assertRaises(ValueError, pay, 0)\n\n"
        "    def test_req_2_pays(self):  # REQ-2\n        self.assertEqual(pay(5), 5)\n")


class GateBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name) / "proj"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", "."], cwd=self.repo, check=True)
        (self.repo / "app.py").write_text(CODE)
        (self.repo / "test_app.py").write_text(TEST)

    def tearDown(self):
        self.tmp.cleanup()

    def as_person(self, *args):
        """Run gate.py with the interactive-terminal check satisfied, the way a person at a terminal would."""
        code = (f"import sys; sys.path.insert(0, {str(GATE.parent)!r}); import gate; "
                f"gate.human_only = lambda what: None; sys.exit(gate.main({list(args)!r}))")
        r = subprocess.run([sys.executable, "-c", code], cwd=self.repo, capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def gate(self, *args, stdin=None, env=None):
        e = {**os.environ, **(env or {})}
        r = subprocess.run([sys.executable, str(GATE), *args], cwd=self.repo, input=stdin, capture_output=True,
                           text=True, env=e)
        return r.returncode, r.stdout + r.stderr

    def configure(self, **cfg):
        cfg.setdefault("commands", {"tests": f'"{sys.executable}" -m unittest -q'})
        (self.repo / ".agentjig" / "gates.json").write_text(json.dumps(cfg))

    def feature_dir(self):
        return self.repo / ".agentjig" / "features" / "pay"

    def make_cli_green(self):
        self.gate("init", "pay", "--profile", "cli")
        self.configure()
        (self.feature_dir() / "requirements.md").write_text("REQ-1 rejects zero\nREQ-2 pays\n")
        (self.feature_dir() / "review.md").write_text("Checked the diff.\nVERDICT: PASS\n")
        self.assertEqual(self.gate("mutate", "--file", "app.py", "--find", "if amount <= 0:",
                                   "--replace", "if False:")[0], 0)
        return self.gate("run")

    def stop(self):
        code, out = self.gate("hook-stop", stdin=json.dumps({"hook_event_name": "Stop", "cwd": str(self.repo)}))
        self.assertEqual(code, 0)
        return json.loads(out)


class Init(GateBase):
    def test_creates_gitignore_once(self):
        self.gate("init", "pay", "--profile", "cli")
        self.gate("init", "pay", "--profile", "cli")
        self.assertEqual((self.repo / ".gitignore").read_text().count("/.agentjig/"), 1)
        status = subprocess.run(["git", "status", "--porcelain", "-uall"], cwd=self.repo, capture_output=True, text=True)
        self.assertNotIn(".agentjig", status.stdout)

    def test_appends_to_existing_gitignore_without_newline(self):
        (self.repo / ".gitignore").write_text("node_modules")
        self.gate("init", "pay", "--profile", "cli")
        self.assertEqual((self.repo / ".gitignore").read_text().splitlines()[0], "node_modules")
        self.assertIn("/.agentjig/", (self.repo / ".gitignore").read_text().splitlines())

    def test_no_gitignore_outside_git(self):
        plain = Path(self.tmp.name) / "plain"
        plain.mkdir()
        subprocess.run([sys.executable, str(GATE), "init", "x", "--profile", "cli"], cwd=plain, capture_output=True)
        self.assertFalse((plain / ".gitignore").exists())
        self.assertTrue((plain / ".agentjig" / "active.json").exists())

    def test_profile_sets_required_gates(self):
        _, out = self.gate("init", "svc", "--profile", "service")
        for g in ("runbook", "threat-model", "health", "docs", "traceability", "mutation"):
            self.assertIn(g, out)
        _, out = self.gate("init", "tool", "--profile", "cli")
        self.assertNotIn("runbook", out)


class Gates(GateBase):
    def test_green_cli_feature_is_ready_and_closes(self):
        code, out = self.make_cli_green()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.gate("status")[0], 0)
        self.assertEqual(self.gate("done")[0], 0)
        self.assertFalse((self.repo / ".agentjig" / "active.json").exists())

    def test_report_is_markdown_with_evidence(self):
        self.make_cli_green()
        code, out = self.gate("report")
        self.assertEqual(code, 0, out)
        self.assertIn("**READY**", out)
        self.assertIn("| mutation | the tests would not notice a broken line | PASS |", out)
        self.assertIn("6 of 6 doubts eliminated", out)
        (self.repo / "app.py").write_text(CODE + "\n# edit\n")
        code, out = self.gate("report")
        self.assertEqual(code, 1)
        self.assertIn("| STALE |", out)

    def test_failing_tests_fail_gate(self):
        self.make_cli_green()
        (self.repo / "app.py").write_text(CODE.replace("return amount", "return -amount"))
        code, out = self.gate("run", "tests")
        self.assertEqual(code, 1)
        self.assertIn("FAIL  tests", out)

    def test_evidence_goes_stale_when_files_change(self):
        self.make_cli_green()
        (self.repo / "app.py").write_text(CODE + "\n# edit\n")
        code, out = self.gate("status")
        self.assertEqual(code, 1)
        self.assertIn("STALE", out)
        self.assertEqual(self.gate("done")[0], 1)

    def test_mutation_survivor_fails_and_file_is_restored(self):
        self.gate("init", "pay", "--profile", "cli")
        self.configure()
        code, out = self.gate("mutate", "--file", "app.py", "--find", "raise ValueError('amount')", "--replace", "pass")
        self.assertEqual(code, 0, out)  # caught: test_req_1 expects the raise
        code, out = self.gate("mutate", "--file", "app.py", "--find", "    return amount", "--replace", "    return amount  # noop")
        self.assertEqual(code, 1)
        self.assertIn("SURVIVED", out)
        self.assertEqual((self.repo / "app.py").read_text(), CODE)

    def test_mutate_refuses_ambiguous_or_outside_paths(self):
        self.gate("init", "pay", "--profile", "cli")
        self.configure()
        self.assertNotEqual(self.gate("mutate", "--file", "app.py", "--find", "amount", "--replace", "x")[0], 0)
        self.assertNotEqual(self.gate("mutate", "--file", "../outside.py", "--find", "a", "--replace", "b")[0], 0)
        self.assertEqual((self.repo / "app.py").read_text(), CODE)

    def test_traceability_names_untested_req(self):
        self.gate("init", "pay", "--profile", "cli")
        self.configure()
        (self.feature_dir() / "requirements.md").write_text("REQ-1\nREQ-2\nREQ-3 refunds\n")
        _, out = self.gate("run", "traceability")
        self.assertIn("REQ-3", out)
        self.assertIn("FAIL", out)

    def test_secrets_gate_finds_token(self):
        self.gate("init", "pay", "--profile", "cli")
        (self.repo / "cfg.py").write_text("T = '" + "ghp_" + "B" * 36 + "'\n")
        code, out = self.gate("run", "secrets")
        self.assertEqual(code, 1)
        self.assertIn("cfg.py:1", out)

    def test_supply_chain_needs_lockfile(self):
        self.gate("init", "pay", "--profile", "cli")
        (self.repo / "package.json").write_text("{}")
        self.assertIn("no lockfile", self.gate("run", "supply-chain")[1])
        (self.repo / "package-lock.json").write_text("{}")
        self.assertIn("PASS", self.gate("run", "supply-chain")[1])

    def test_supply_chain_pins_are_exact(self):
        self.gate("init", "pay", "--profile", "cli")
        req = self.repo / "requirements.txt"
        for loose in ('requests>=2 ; python_version == "3.9"', "flask @ git+https://example.com/flask", "numpy",
                      "django~=4.2", "x==1.*"):
            req.write_text(loose + "\n")
            self.assertIn("not pinned exactly", self.gate("run", "supply-chain")[1], loose)
        req.write_text('requests==2.32.3 ; python_version >= "3.9"\nlib @ git+https://example.com/lib@' + "a" * 40 + "\n")
        self.assertIn("PASS", self.gate("run", "supply-chain")[1])
        req.unlink()
        (self.repo / "package.json").write_text('{"dependencies": {"left-pad": "*"}}')
        (self.repo / "package-lock.json").write_text("")
        out = self.gate("run", "supply-chain")[1]
        self.assertIn("is empty", out)
        self.assertIn("unbounded versions", out)

    def test_review_needs_last_verdict_pass(self):
        self.gate("init", "pay", "--profile", "cli")
        (self.feature_dir() / "review.md").write_text("VERDICT: PASS\nre-review\nVERDICT: FAIL\n")
        self.assertEqual(self.gate("run", "review")[0], 1)
        (self.feature_dir() / "review.md").write_text("VERDICT: FAIL\nfixed\nVERDICT: PASS\n")
        self.assertEqual(self.gate("run", "review")[0], 0)

    def test_service_documents_need_their_words(self):
        self.gate("init", "svc", "--profile", "service")
        fd = self.repo / ".agentjig" / "features" / "svc"
        (fd / "runbook.md").write_text("How to deploy and monitor.")
        self.assertIn("lacks: rollback", self.gate("run", "runbook")[1])
        (self.repo / "server.py").write_text("ROUTES = {'/healthz': ok}\n")
        self.assertIn("PASS", self.gate("run", "health")[1])

    def test_not_applicable_and_configured_extras(self):
        self.gate("init", "pay", "--profile", "cli")
        self.configure(not_applicable=["supply-chain"],
                       commands={"tests": f'"{sys.executable}" -m unittest -q', "lint": "exit 3"})
        _, out = self.gate("status")
        self.assertNotIn("supply-chain", out)
        self.assertIn("lint", out)

    def test_waive_and_pause_need_a_person(self):
        self.gate("init", "pay", "--profile", "cli")
        code, out = self.gate("waive", "mutation", "--reason", "x")
        self.assertNotEqual(code, 0)
        self.assertIn("human decision", out)
        self.assertNotEqual(self.gate("pause")[0], 0)
        self.assertNotEqual(self.gate("waive", "mutation", "--reason", "x",
                                      env={"AGENTJIG_ALLOW_NONINTERACTIVE": "1"})[0], 0)  # no escape hatch
        code, _ = self.as_person("waive", "mutation", "--reason", "legacy code")
        self.assertEqual(code, 0)
        self.assertIn("WAIVED", self.gate("status")[1])


class Hardening(GateBase):
    """Mutation and evidence can't be faked: green baseline, no verdict on broken runs, staleness rules."""
    def setUp(self):
        super().setUp()
        self.gate("init", "pay", "--profile", "cli")
        self.configure()

    def mutate(self, find="if amount <= 0:", replace="if False:", file="app.py"):
        return self.gate("mutate", "--file", file, "--find", find, "--replace", replace)

    def test_mutate_needs_green_baseline(self):
        (self.repo / "app.py").write_text(CODE.replace("return amount", "return -amount"))
        code, out = self.mutate()
        self.assertNotEqual(code, 0)
        self.assertIn("must pass before mutating", out)
        self.assertNotIn("mutation", json.loads((self.feature_dir() / "evidence.json").read_text()
                                                if (self.feature_dir() / "evidence.json").exists() else "{}"))

    def test_mutate_broken_command_or_timeout_gives_no_verdict(self):
        self.configure(commands={"tests": "definitely-not-a-command-xyz"})
        self.assertIn("must pass before mutating", self.mutate()[1])
        slow = f'"{sys.executable}" -c "import time; time.sleep(3)"'
        self.configure(commands={"tests": slow}, timeout=1)
        code, out = self.mutate()
        self.assertNotEqual(code, 0)
        self.assertNotIn("PASS", out)
        code, out = self.gate("run", "tests")
        self.assertIn("FAIL", out)  # a timed-out suite never passes

    def test_mutate_refuses_test_files_noops_and_paths_outside(self):
        self.assertIn("test file", self.mutate(file="test_app.py", find="pay(5), 5", replace="pay(5), 6")[1])
        self.assertIn("must change", self.mutate(replace="if amount <= 0:")[1])
        outside = Path(self.tmp.name) / "outside.py"
        outside.write_text("x = 1\n")
        self.assertIn("not a file inside the repo", self.mutate(file=str(outside), find="x = 1", replace="x = 2")[1])
        self.assertIn("exactly once", self.mutate(find="amount", replace="amt")[1])
        self.assertEqual((self.repo / "app.py").read_text(), CODE)
        self.assertEqual(outside.read_text(), "x = 1\n")

    def test_mutate_keeps_crlf(self):
        (self.repo / "app.py").write_bytes(CODE.replace("\n", "\r\n").encode())
        self.assertEqual(self.mutate()[0], 0)
        self.assertIn(b"\r\n", (self.repo / "app.py").read_bytes())
        self.assertNotIn(b"\r\r", (self.repo / "app.py").read_bytes())

    def test_bytecode_and_coverage_files_do_not_make_evidence_stale(self):
        env = {k: v for k, v in os.environ.items() if k != "PYTHONDONTWRITEBYTECODE"}
        for _ in range(2):
            subprocess.run([sys.executable, str(GATE), "mutate", "--file", "app.py", "--find", "if amount <= 0:",
                            "--replace", "if False:"], cwd=self.repo, env=env, capture_output=True)
            subprocess.run([sys.executable, str(GATE), "run", "tests"], cwd=self.repo, env=env, capture_output=True)
        (self.repo / ".coverage").write_text("x")
        out = subprocess.run([sys.executable, str(GATE), "status"], cwd=self.repo, env=env, capture_output=True,
                             text=True).stdout
        self.assertRegex(out, r"PASS\s+tests")
        self.assertRegex(out, r"PASS\s+mutation")

    def test_review_flip_and_new_requirement_go_stale(self):
        code, out = self.make_cli_green()
        self.assertEqual(self.gate("status")[0], 0)
        (self.feature_dir() / "review.md").write_text("VERDICT: FAIL\n")
        (self.feature_dir() / "requirements.md").write_text("REQ-1\nREQ-2\nREQ-9\n")
        out = self.gate("status")[1]
        self.assertRegex(out, r"STALE\s+review")
        self.assertRegex(out, r"STALE\s+traceability")

    def test_failed_evidence_blocks_status_done_and_hook(self):
        self.gate("run", "tests")
        ev = json.loads((self.feature_dir() / "evidence.json").read_text())
        ev["tests"]["status"] = "FAIL"
        (self.feature_dir() / "evidence.json").write_text(json.dumps(ev))
        self.assertRegex(self.gate("status")[1], r"FAIL\s+tests")
        self.assertEqual(self.gate("done")[0], 1)
        self.assertEqual(self.stop()["decision"], "block")

    def test_profile_cannot_be_swapped_by_the_agent(self):
        code, out = self.gate("init", "pay", "--profile", "service")
        self.assertNotEqual(code, 0)
        self.assertIn("human decision", out)
        self.assertNotEqual(self.gate("init", "other", "--profile", "cli")[0], 0)
        self.assertEqual(self.gate("init", "pay", "--profile", "cli")[0], 0)  # same feature, same profile: fine
        self.assertEqual(self.as_person("init", "pay", "--profile", "service")[0], 0)
        self.assertNotEqual(self.gate("init", "..", "--profile", "cli")[0], 0)

    def test_unknown_gate_fails(self):
        self.assertIn("unknown gate", self.gate("run", "made-up")[1])

    def test_hook_stop_survives_bad_state_and_input(self):
        (self.feature_dir() / "evidence.json").write_text('{"tests": "oops"}')
        (self.repo / "app.py").write_text(CODE + "\n#\n")
        out = self.stop()
        self.assertIn("could not be checked", out["systemMessage"])
        code, raw = self.gate("hook-stop", stdin="[1]")
        self.assertEqual(code, 0)
        json.loads(raw)


class ResearchMechanisms(GateBase):
    """Mechanisms adapted from the papers in docs/design/production-loop.md."""
    def setUp(self):
        super().setUp()
        self.gate("init", "pay", "--profile", "cli")
        self.configure()

    def test_mutant_suggestions_target_changed_non_arid_lines(self):  # Google 2021
        subprocess.run(["git", "add", "-A"], cwd=self.repo)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base"], cwd=self.repo)
        (self.repo / "app.py").write_text(CODE + "\nimport os\nprint('debug ' + str(1))\ndef cap(x):\n    return x if x < 100 else 100\n")
        code, out = self.gate("mutants")
        self.assertEqual(code, 0, out)
        self.assertIn("app.py:9", out)
        self.assertIn("x <= 100", out)
        self.assertNotIn("import os", out)
        self.assertNotIn("print(", out)
        self.assertNotIn("app.py:2", out)  # unchanged line

    def test_every_recorded_mutant_must_be_killed(self):  # Meta ACH: a survivor is open evidence
        self.assertEqual(self.gate("mutate", "--file", "app.py", "--find", "if amount <= 0:", "--replace", "if False:")[0], 0)
        code, out = self.gate("mutate", "--file", "app.py", "--find", "    return amount", "--replace", "    return amount or 1")
        self.assertEqual(code, 1)
        self.assertIn("1 of 2 mutants killed", out)
        self.assertRegex(self.gate("status")[1], r"FAIL\s+mutation")
        (self.repo / "test_app.py").write_text(TEST + "\n    def test_req_2_zero_like(self):  # REQ-2\n"
                                               "        self.assertEqual(pay(0.5), 0.5)\n")
        self.gate("mutate", "--file", "app.py", "--find", "    return amount", "--replace", "    return amount or 1")
        out = self.gate("mutate", "--file", "app.py", "--find", "    return amount", "--replace", "    return 1")[1]
        self.assertIn("killed", out.lower())

    def test_timeout_kills_the_whole_command_tree(self):
        sys.path.insert(0, str(GATE.parent))
        import gate
        t = time.monotonic()  # the shell runs a child, so killing only the shell would leave the pipe open
        code, out = gate.run_cmd(f'"{sys.executable}" -c "import time; time.sleep(60)" && echo done', self.repo, timeout=2)
        self.assertEqual(code, 124, out)
        self.assertLess(time.monotonic() - t, 20)

    def test_a_failing_git_status_never_reads_as_clean(self):
        # mock stands in for an old git that rejects --no-optional-locks (exit 129); it is not a result
        sys.path.insert(0, str(GATE.parent))
        import gate
        real = gate.git
        gate.git = lambda root, *a, **k: (129, "error: unknown option `no-optional-locks'")
        try:
            with self.assertRaises(SystemExit) as e:
                gate.dirty_files(self.repo)
        finally:
            gate.git = real
        self.assertIn("git status failed: error: unknown option", str(e.exception))

    def test_hanging_mutant_gives_no_verdict(self):
        self.configure(commands={"tests": f'"{sys.executable}" -m unittest -q'}, timeout=5)
        code, out = self.gate("mutate", "--file", "app.py", "--find", "    return amount", "--replace",
                              "    while True: pass")
        self.assertNotEqual(code, 0)
        self.assertIn("could not run to completion", out)

    def test_worst_reviewer_wins(self):  # SWE-bench Verified: highest-severity label
        self.configure(reviewers=2)
        r1, r2 = self.feature_dir() / "review.md", self.feature_dir() / "review-2.md"
        r1.write_text("Reviewer A checked the diff.\nVERDICT: PASS\n")
        self.assertIn("1 of 2 distinct review", self.gate("run", "review")[1])
        r2.write_text("Reviewer B: rounding bug.\nVERDICT: FAIL\n")
        self.assertEqual(self.gate("run", "review")[0], 1)
        r2.write_text("Reviewer B checked tests.\nVERDICT: PASS\n")
        self.assertEqual(self.gate("run", "review")[0], 0)
        r1.write_text("Reviewer A found a leak.\nVERDICT: FAIL\n")  # the later-sorted reviewer objects
        self.assertEqual(self.gate("run", "review")[0], 1)
        r1.write_text(r2.read_text())  # a copy is not a second reviewer
        self.assertIn("1 of 2 distinct review", self.gate("run", "review")[1])

    def test_review_needs_a_parseable_verdict(self):
        r = self.feature_dir() / "review.md"
        for text in ("VERDICT: **FAIL**\n", "Verdict - FAIL\n", "VERDICT: REJECT\n", "Looks fine to me.\n"):
            r.write_text(text)
            self.assertEqual(self.gate("run", "review")[0], 1, text)
        r.write_text("Notes...\n**VERDICT: PASS**\n")
        self.assertEqual(self.gate("run", "review")[0], 0)

    def test_flaky_tests_fail(self):  # TestGen-LLM: pass on every run
        flip = self.repo / "flip.py"
        flip.write_text("import os, sys\np = os.path.join(os.path.dirname(__file__), '.n')\n"
                        "n = int(open(p).read()) if os.path.exists(p) else 0\nopen(p, 'w').write(str(n + 1))\n"
                        "sys.exit(n % 2)\n")
        self.configure(commands={"tests": f'"{sys.executable}" flip.py'}, runs=3)
        code, out = self.gate("run", "tests")
        self.assertEqual(code, 1)
        self.assertIn("FLAKY", out)

    def test_policy_change_reopens_evidence(self):  # Bazel: policy is an input
        self.gate("run", "tests")
        self.configure(commands={"tests": f'"{sys.executable}" -m unittest -q'}, runs=5)
        self.assertRegex(self.gate("status")[1], r"STALE\s+tests")

    def test_waivers_expire(self):  # TUF: never trust an expired grant
        self.as_person("waive", "mutation", "--reason", "legacy", "--days", "0")
        self.assertRegex(self.gate("status")[1], r"NOT-CHECKED\s+mutation")
        self.as_person("waive", "mutation", "--reason", "legacy", "--days", "3")
        out = self.gate("status")[1]
        self.assertRegex(out, r"WAIVED\s+mutation")
        self.assertIn("1 accepted by a person", out)


class ThreatModelAndJUnit(GateBase):
    def setUp(self):
        super().setUp()
        self.gate("init", "svc", "--profile", "service")
        self.fd = self.repo / ".agentjig" / "features" / "svc"
        (self.fd / "requirements.md").write_text("REQ-1 rejects zero\nREQ-2 pays\n")

    def threat(self, **over):
        data = {"losses": [{"id": "L-1", "text": "customer is charged wrongly"}],
                "hazards": [{"id": "H-1", "text": "a non-positive amount is accepted", "losses": ["L-1"]}],
                "ucas": [{"id": "UCA-1", "type": "provided", "action": "pay()", "context": "amount <= 0",
                          "hazards": ["H-1"], "mitigation": {"text": "reject", "req": "REQ-1"}}]}
        data.update(over)
        (self.fd / "threat.json").write_text(json.dumps(data))
        return self.gate("run", "threat-model")

    def test_stpa_threat_model_traces_to_tested_requirement(self):  # STPA Handbook 2018
        code, out = self.threat()
        self.assertEqual(code, 0, out)
        self.assertIn("1 unsafe control actions", out)
        bad_type = [{"id": "UCA-1", "type": "sometimes", "action": "pay()", "context": "x", "hazards": ["H-1"],
                     "mitigation": {"req": "REQ-1"}}]
        self.assertIn("type must be one of", self.threat(ucas=bad_type)[1])
        untested = [{"id": "UCA-1", "type": "provided", "action": "pay()", "context": "x", "hazards": ["H-1"],
                     "mitigation": {"req": "REQ-7"}}]
        (self.fd / "requirements.md").write_text("REQ-1\nREQ-2\nREQ-7 new\n")
        self.assertIn("REQ-7 has no test", self.threat(ucas=untested)[1])
        self.assertIn("has no unsafe control action", self.threat(ucas=[])[1])
        orphan = [{"id": "H-1", "text": "x", "losses": ["L-9"]}]
        self.assertIn("known losses", self.threat(hazards=orphan)[1])
        mixed = [{"id": "H-1", "text": "x", "losses": ["L-1", "L-9"]}]
        self.assertIn("known losses", self.threat(hazards=mixed)[1])

    def test_threat_json_change_reopens_gate(self):
        self.threat()
        (self.fd / "threat.json").write_text((self.fd / "threat.json").read_text().replace("customer", "client"))
        self.assertRegex(self.gate("status")[1], r"STALE\s+threat-model")

    def junit(self, xml, exit_code=0):
        (self.repo / "report.xml").unlink(missing_ok=True)
        writer = self.repo / "w.py"
        writer.write_text(f"import sys; open('report.xml','w').write({xml!r}); sys.exit({exit_code})\n")
        (self.repo / ".agentjig" / "gates.json").write_text(json.dumps(
            {"commands": {"tests": f'"{sys.executable}" w.py'}, "junit": {"tests": "report.xml"}}))
        return self.gate("run", "tests")

    def test_junit_overrides_a_lying_exit_code(self):  # UTBoost: parse results, not exit codes
        ok = '<testsuite tests="2" failures="0" errors="0"><testcase name="a"/><testcase name="b"/></testsuite>'
        self.assertEqual(self.junit(ok)[0], 0)
        bad = '<testsuites><testsuite tests="2" failures="1"><testcase name="a"><failure/></testcase></testsuite></testsuites>'
        self.assertIn("1 failing although", self.junit(bad)[1])
        self.assertIn("no test that actually ran", self.junit('<testsuite tests="0"/>')[1])
        bomb = '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><testsuite tests="1"><testcase name="&a;"/></testsuite>'
        self.assertIn("DOCTYPE", self.junit(bomb)[1])

    def test_stale_junit_report_fails(self):
        ok = '<testsuite tests="1"><testcase name="a"/></testsuite>'
        (self.repo / "report.xml").write_text(ok)
        os.utime(self.repo / "report.xml", (1, 1))
        (self.repo / ".agentjig" / "gates.json").write_text(json.dumps(
            {"commands": {"tests": f'"{sys.executable}" -c "pass"'}, "junit": {"tests": "report.xml"}}))
        self.assertIn("older than this run", self.gate("run", "tests")[1])

    def test_stats_flags_often_waived_gates(self):  # Parasuraman & Riley 1997
        for _ in range(3):
            self.as_person("waive", "health", "--reason", "no server in this repo")
        out = self.gate("stats")[1]
        self.assertRegex(out, r"health\s+0\s+3")
        self.assertIn("false alarm", out)


class PerGateInputs(GateBase):
    def test_docs_stay_fresh_when_code_changes_and_vice_versa(self):
        self.gate("init", "svc", "--profile", "service")
        self.configure()
        fd = self.repo / ".agentjig" / "features" / "svc"
        (fd / "runbook.md").write_text("deploy, monitor, rollback")
        (self.repo / "README.md").write_text("Install. Run it. Config via environment variable.")
        self.gate("run", "runbook", "docs", "tests")
        (self.repo / "app.py").write_text(CODE + "\n# change\n")
        out = self.gate("status")[1]
        self.assertRegex(out, r"PASS\s+runbook")
        self.assertRegex(out, r"PASS\s+docs")
        self.assertRegex(out, r"STALE\s+tests")
        self.gate("run", "tests")
        (fd / "runbook.md").write_text("deploy, monitor, rollback, and alerts")
        out = self.gate("status")[1]
        self.assertRegex(out, r"STALE\s+runbook")
        self.assertRegex(out, r"PASS\s+tests")

    def test_status_names_open_doubts(self):
        self.gate("init", "pay", "--profile", "cli")
        out = self.gate("status")[1]
        self.assertIn("0 of 6 doubts eliminated", out)
        self.assertIn("open doubt (NOT-CHECKED): the tests would not notice a broken line", out)


class SealHelpers(GateBase):
    def commit(self, msg="work"):
        subprocess.run(["git", "add", "-A"], cwd=self.repo, check=True)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", msg], cwd=self.repo, check=True)

    def note(self, rev="HEAD"):
        return subprocess.run(["git", "notes", "--ref=refs/notes/agentjig", "show", rev], cwd=self.repo,
                              capture_output=True, text=True).stdout

    def sealed(self):
        self.make_cli_green()
        self.commit()
        code, out = self.gate("seal")
        self.assertEqual(code, 0, out)



class SealVerify(SealHelpers):
    def test_seal_refuses_dirty_tree_and_open_gates(self):
        self.make_cli_green()
        code, out = self.gate("seal")  # nothing committed yet
        self.assertNotEqual(code, 0)
        self.commit()
        (self.repo / "app.py").write_text(CODE + "\n# wip\n")
        code, out = self.gate("seal")
        self.assertIn("commit first", out)
        self.commit("wip")
        self.assertEqual(self.gate("seal")[0], 1)  # evidence is stale against the new commit
        self.assertEqual(self.note(), "")

    def test_seal_is_in_toto_note_and_verifies(self):
        self.sealed()
        st = json.loads(self.note())
        self.assertEqual(st["_type"], "https://in-toto.io/Statement/v1")
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.repo, capture_output=True, text=True).stdout.strip()
        self.assertEqual(st["subject"][0]["digest"]["gitCommit"], head)
        self.assertIn("REQ-1", st["predicate"]["documents"]["requirements.md"])
        self.assertIsNone(st["predicate"]["previous"])
        self.assertEqual(st["predicate"]["verificationResult"], "PASSED")  # SLSA VSA shape
        self.assertIn("mutation", st["predicate"]["policy"]["gates"])
        code, out = self.gate("verify", "--rerun", "--cmd", f'tests="{sys.executable}" -m unittest -q')
        self.assertEqual(code, 0, out)
        self.assertIn("VERIFIED", out)
        status = subprocess.run(["git", "status", "--porcelain"], cwd=self.repo, capture_output=True, text=True).stdout
        self.assertEqual(status, "")  # the ledger never touches the working tree

    def test_verify_rejects_forged_or_moved_seal(self):
        self.sealed()
        st = json.loads(self.note())
        st["predicate"]["gates"]["traceability"]["verdict"] = "FAIL"
        subprocess.run(["git", "notes", "--ref=refs/notes/agentjig", "add", "-f", "-m", json.dumps(st), "HEAD"], cwd=self.repo)
        self.assertIn("traceability: sealed as FAIL", self.gate("verify")[1])
        (self.repo / "extra.py").write_text("x = 1\n")
        self.commit("later")
        subprocess.run(["git", "notes", "--ref=refs/notes/agentjig", "copy", "-f", "HEAD~1", "HEAD"], cwd=self.repo)
        code, out = self.gate("verify")
        self.assertEqual(code, 1)
        self.assertIn("seal names commit", out)

    def test_rerun_catches_evidence_that_does_not_hold(self):
        self.sealed()
        st = json.loads(self.note())
        st["predicate"]["documents"]["requirements.md"] = "REQ-1\nREQ-2\nREQ-9 untested\n"
        subprocess.run(["git", "notes", "--ref=refs/notes/agentjig", "add", "-f", "-m", json.dumps(st), "HEAD"], cwd=self.repo)
        code, out = self.gate("verify", "--rerun")
        self.assertEqual(code, 1)
        self.assertIn("traceability", out)

    def test_hash_chain_detects_rewritten_history(self):
        self.sealed()
        self.assertEqual(self.gate("done")[0], 0)
        self.gate("init", "pay2", "--profile", "cli")
        self.configure()
        fd = self.repo / ".agentjig" / "features" / "pay2"
        (fd / "requirements.md").write_text("REQ-1\nREQ-2\n")
        (fd / "review.md").write_text("VERDICT: PASS\n")
        (self.repo / "more.py").write_text("y = 2\n")
        self.gate("mutate", "--file", "app.py", "--find", "if amount <= 0:", "--replace", "if False:")
        self.gate("run")
        self.commit("second")
        self.assertEqual(self.gate("seal")[0], 0)
        self.assertEqual(json.loads(self.note())["predicate"]["previous"]["commit"][:7],
                         subprocess.run(["git", "rev-parse", "--short=7", "HEAD~1"], cwd=self.repo,
                                        capture_output=True, text=True).stdout.strip())
        first = json.loads(self.note("HEAD~1"))
        first["predicate"]["summary"] = "edited later"
        subprocess.run(["git", "notes", "--ref=refs/notes/agentjig", "add", "-f", "-m", json.dumps(first), "HEAD~1"], cwd=self.repo)
        code, out = self.gate("verify")
        self.assertEqual(code, 1)
        self.assertIn("hash chain broken", out)

    def test_verify_rejects_wrong_tree(self):
        self.sealed()
        st = json.loads(self.note())
        st["subject"][0]["digest"]["gitTree"] = "0" * 40
        subprocess.run(["git", "notes", "--ref=refs/notes/agentjig", "add", "-f", "-m", json.dumps(st), "HEAD"], cwd=self.repo)
        self.assertIn("tree does not match", self.gate("verify")[1])

    def test_verify_rerun_works_in_a_fresh_clone_without_agentjig_state(self):
        self.sealed()
        clone = Path(self.tmp.name) / "ci"
        subprocess.run(["git", "clone", "-q", str(self.repo), str(clone)], check=True)
        subprocess.run(["git", "fetch", "-q", "origin", "refs/notes/agentjig:refs/notes/agentjig"], cwd=clone, check=True)
        r = subprocess.run([sys.executable, str(GATE), "verify", "--rerun"], cwd=clone, capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)  # CI must say how to run the tests; "recorded" is not a re-check
        self.assertIn("tests: cannot be re-run here", r.stdout)
        r = subprocess.run([sys.executable, str(GATE), "verify", "--rerun", "--cmd",
                            f'tests="{sys.executable}" -m unittest -q'], cwd=clone, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"re-check tests\s+PASS")
        self.assertRegex(r.stdout, r"re-check mutation\s+see score")  # CI measures mutation with score.py

    def test_rerun_catches_a_gate_that_now_fails(self):
        self.sealed()
        st = json.loads(self.note())
        fake_token_line = "T = '" + "ghp_" + "C" * 36 + "'\n"  # built at runtime: a scanner fixture, not a credential
        (self.repo / "cfg.py").write_text(fake_token_line)
        self.commit("adds a secret")
        code = (f"import sys; sys.path.insert(0, {str(GATE.parent)!r}); import gate; from pathlib import Path; "
                f"print(gate.inputs_digest('secrets', Path('.'), Path('.agentjig/features/pay'), files_only=True))")
        digest = subprocess.run([sys.executable, "-c", code], cwd=self.repo, capture_output=True, text=True).stdout.strip()
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.repo, capture_output=True, text=True).stdout.strip()
        tree = subprocess.run(["git", "rev-parse", "HEAD^{tree}"], cwd=self.repo, capture_output=True, text=True).stdout.strip()
        st["subject"][0]["digest"] = {"gitCommit": head, "gitTree": tree}
        st["predicate"]["gates"]["secrets"]["files_digest"] = digest
        st["predicate"]["previous"] = {"commit": subprocess.run(["git", "rev-parse", "HEAD~1"], cwd=self.repo,
                                       capture_output=True, text=True).stdout.strip(), "sha256": __import__("hashlib")
                                       .sha256(self.note("HEAD~1").encode()).hexdigest()}
        subprocess.run(["git", "notes", "--ref=refs/notes/agentjig", "add", "-f", "-m", json.dumps(st, indent=2, sort_keys=True), "HEAD"], cwd=self.repo)
        code, out = self.gate("verify", "--rerun")
        self.assertEqual(code, 1, out)
        self.assertIn("secrets: sealed PASS but re-check says FAIL", out)

    def test_rerun_rejects_evidence_recorded_on_other_files(self):
        self.sealed()
        st = json.loads(self.note())
        st["predicate"]["gates"]["mutation"]["files_digest"] = "0" * 16
        subprocess.run(["git", "notes", "--ref=refs/notes/agentjig", "add", "-f", "-m",
                        json.dumps(st, indent=2, sort_keys=True), "HEAD"], cwd=self.repo)
        code, out = self.gate("verify", "--rerun")
        self.assertEqual(code, 1)
        self.assertIn("mutation: its inputs", out)

    def test_verify_without_seal_fails(self):
        self.commit()
        code, out = self.gate("verify")
        self.assertEqual(code, 1)
        self.assertIn("no agentjig seal", out)


class SealTrust(SealHelpers):
    """verify trusts nothing in a seal: gates from the profile, the whole chain, hostile notes fail closed."""
    UNITTEST = None

    def rev(self, r="HEAD"):
        return subprocess.run(["git", "rev-parse", r], cwd=self.repo, capture_output=True, text=True).stdout.strip()

    def put(self, st, rev="HEAD"):
        subprocess.run(["git", "notes", "--ref=refs/notes/agentjig", "add", "-f", "-m",
                        json.dumps(st, indent=2, sort_keys=True), rev], cwd=self.repo, check=True)

    def forge(self, st):
        """An attacker who recomputes everything a checker could compare: subject, tree, chain, file digests."""
        code = (f"import sys, json; sys.path.insert(0, {str(GATE.parent)!r}); import gate; from pathlib import Path; "
                "print(json.dumps({g: gate.inputs_digest(g, Path('.'), Path('.agentjig/features/pay'), files_only=True) "
                "for g in sys.argv[1:]}))")
        digests = json.loads(subprocess.run([sys.executable, "-c", code, *st["predicate"]["gates"]], cwd=self.repo,
                                            capture_output=True, text=True).stdout)
        for g, d in digests.items():
            st["predicate"]["gates"][g]["files_digest"] = d
        st["subject"][0]["digest"] = {"gitCommit": self.rev(), "gitTree": self.rev("HEAD^{tree}")}
        prev = self.note("HEAD~1")
        st["predicate"]["previous"] = {"commit": self.rev("HEAD~1"),
                                       "sha256": __import__("hashlib").sha256(prev.encode()).hexdigest()} if prev else None
        self.put(st)

    def verify(self, *extra):
        return self.gate("verify", "--rerun", "--cmd", f'tests="{sys.executable}" -m unittest -q', *extra)

    def test_forged_seal_on_broken_commit_fails_rerun(self):
        self.sealed()
        st = json.loads(self.note())
        (self.repo / "app.py").write_text(CODE.replace("return amount", "return -amount"))
        self.commit("breaks pay")
        self.forge(st)
        code, out = self.verify()
        self.assertEqual(code, 1, out)
        self.assertIn("tests: sealed PASS but re-check says FAIL", out)

    def test_waived_or_invented_gates_never_verify_without_people(self):
        self.sealed()
        base = json.loads(self.note())
        st = json.loads(json.dumps(base))
        for r in st["predicate"]["gates"].values():
            r["verdict"] = "WAIVED"
        st["predicate"]["waivers"] = ["tests"]
        self.put(st)
        out = self.verify()[1]
        self.assertIn("WAIVED without a current waiver record", out)
        st = json.loads(json.dumps(base))
        st["predicate"]["gates"] = {"vibes": {"verdict": "PASS"}}
        self.put(st)
        out = self.verify()[1]
        self.assertIn("omits gates its profile requires", out)
        self.assertIn("unknown gates: vibes", out)

    def test_current_waiver_needs_the_workflow_to_allow_it(self):
        self.sealed()
        st = json.loads(self.note())
        st["predicate"]["gates"]["review"]["verdict"] = "WAIVED"
        st["predicate"]["waivers"] = {"review": {"by": "dev", "reason": "pairing", "expires": (__import__("datetime").datetime.now(__import__("datetime").timezone.utc)
                                                                         + __import__("datetime").timedelta(days=10)).isoformat()}}
        self.put(st)
        self.assertIn("--allow-waived", self.verify()[1])
        code, out = self.verify("--allow-waived", "review")
        self.assertEqual(code, 0, out)
        st["predicate"]["waivers"]["review"]["expires"] = "2000-01-01T00:00:00+00:00"
        self.put(st)
        self.assertNotEqual(self.verify("--allow-waived", "review")[0], 0)

    def test_chain_is_checked_all_the_way_back(self):
        self.sealed()
        for i in (1, 2):
            self.assertEqual(self.gate("done")[0], 0) if i == 1 else None
            self.gate("init", f"f{i}", "--profile", "cli")
            self.configure()
            fd = self.repo / ".agentjig" / "features" / f"f{i}"
            (fd / "requirements.md").write_text("REQ-1\nREQ-2\n")
            (fd / "review.md").write_text(f"Reviewer {i}.\nVERDICT: PASS\n")
            (self.repo / f"m{i}.py").write_text(f"v = {i}\n")
            self.gate("mutate", "--file", "app.py", "--find", "if amount <= 0:", "--replace", "if False:")
            self.gate("run")
            self.commit(f"c{i}")
            self.assertEqual(self.gate("seal")[0], 0, self.gate("status")[1])
            self.gate("done")
        first = json.loads(self.note("HEAD~2"))
        first["predicate"]["feature"] = "rewritten"
        self.put(first, "HEAD~2")
        out = self.gate("verify")[1]
        self.assertIn("hash chain broken", out)

    def test_hostile_notes_fail_closed_without_traceback(self):
        self.sealed()
        for bad in ('"x"', "[]", '{"predicate": "x"}', '{"_type": 1, "subject": [], "predicate": {}}',
                    json.dumps({"subject": [{"digest": {}}], "predicate": {"gates": [1, 2]}}),
                    json.dumps({"subject": [{"digest": {}}], "predicate": {"gates": {"tests": None}}})):
            subprocess.run(["git", "notes", "--ref=refs/notes/agentjig", "add", "-f", "-m", bad, "HEAD"], cwd=self.repo)
            code, out = self.verify()
            self.assertEqual(code, 1, bad)
            self.assertNotIn("Traceback", out)
            self.assertIn("NOT VERIFIED", out)

    def test_documents_from_a_note_cannot_escape_the_temp_folder(self):
        self.sealed()
        st = json.loads(self.note())
        name = f"escape-{os.getpid()}.md"
        st["predicate"]["documents"]["../" + name] = "x"  # would land in the system temp folder
        self.put(st)
        self.verify()
        landed = Path(tempfile.gettempdir(), name)
        try:
            self.assertFalse(landed.exists())
        finally:
            landed.unlink(missing_ok=True)

    def test_crlf_and_long_documents_seal_and_verify(self):
        self.make_cli_green()
        (self.feature_dir() / "review.md").write_bytes(("long notes\r\n" * 6000 + "VERDICT: PASS\r\n").encode())
        self.gate("run", "review")
        self.commit()
        self.assertEqual(self.gate("seal")[0], 0)
        code, out = self.verify()
        self.assertEqual(code, 0, out)


class MutantSafety(GateBase):
    def setUp(self):
        super().setUp()
        self.gate("init", "pay", "--profile", "cli")
        self.configure()

    def test_mutants_base_cannot_be_an_option(self):
        code, out = self.gate("mutants", "--base=--output=.agentjig/paused")
        self.assertNotEqual(code, 0)
        self.assertFalse((self.repo / ".agentjig" / "paused").exists())

    @unittest.skipIf(os.name == "nt", "checks POSIX shell quoting")
    def test_mutant_suggestions_are_shell_quoted(self):
        subprocess.run(["git", "add", "-A"], cwd=self.repo)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "b"], cwd=self.repo)
        (self.repo / "evil.js").write_text("const a = x > 1 ? `$(touch INJECTED)` : 0;\n")
        out = self.gate("mutants")[1]
        line = next(ln for ln in out.splitlines() if "gate.py mutate" in ln)
        subprocess.run(["sh", "-c", "set -- " + line.split("gate.py mutate", 1)[1]], cwd=self.repo)
        self.assertFalse((self.repo / "INJECTED").exists())

    def test_mutants_work_before_the_first_commit(self):
        (self.repo / "lib.py").write_text("def ok(n):\n    return n > 0\n")
        code, out = self.gate("mutants")
        self.assertEqual(code, 0, out)
        self.assertIn("n >= 0", out)

    def test_run_cannot_touch_mutation_or_store_unknown_gates(self):
        self.assertIn("recorded by `gate.py mutate`", self.gate("run", "mutation")[1])
        self.assertNotEqual(self.gate("run", "nosuch")[0], 0)
        ev = self.feature_dir() / "evidence.json"
        self.assertFalse(ev.exists() and "nosuch" in ev.read_text())

    def test_syntax_error_mutants_and_conftest_give_no_verdict(self):
        code, out = self.gate("mutate", "--file", "app.py", "--find", "def pay(amount):", "--replace", "def pay(amount:")
        self.assertNotEqual(code, 0)
        self.assertIn("does not compile", out)
        (self.repo / "conftest.py").write_text("X = 1\n")
        self.assertIn("test file", self.gate("mutate", "--file", "conftest.py", "--find", "X = 1", "--replace", "X = 2")[1])

    def test_waivers_without_expiry_are_not_forever(self):
        (self.feature_dir() / "waivers.json").write_text(json.dumps({"mutation": {"by": "x", "reason": "y"}}))
        self.assertRegex(self.gate("status")[1], r"NOT-CHECKED\s+mutation")
        self.assertNotEqual(self.as_person("waive", "mutation", "--reason", "x", "--days", "400")[0], 0)

    def test_bad_config_does_not_crash(self):
        (self.repo / ".agentjig" / "gates.json").write_text("[1]")
        self.assertNotIn("Traceback", self.gate("status")[1])
        (self.repo / ".agentjig" / "gates.json").write_text('{"runs": "abc", "commands": {"tests": "true"}}')
        self.assertNotIn("Traceback", self.gate("run", "tests")[1])
        (self.repo / ".agentjig" / "active.json").write_text('{"feature": "pay", "profile": "weird"}')
        code, out = self.gate("status")
        self.assertEqual(code, 2)
        self.assertIn("unknown profile", out)


class CiHelpers(SealHelpers):
    """Helpers for CI re-run tests; no tests here, so subclasses don't run any twice."""
    def cmd(self):
        return ["--cmd", f'tests="{sys.executable}" -m unittest -q']

    def put(self, st, rev="HEAD"):
        subprocess.run(["git", "notes", "--ref=refs/notes/agentjig", "add", "-f", "-m",
                        json.dumps(st, indent=2, sort_keys=True), rev], cwd=self.repo, check=True)

    def clone(self):
        c = Path(self.tmp.name) / f"ci{len(list(Path(self.tmp.name).glob('ci*')))}"
        subprocess.run(["git", "clone", "-q", str(self.repo), str(c)], check=True)
        subprocess.run(["git", "fetch", "-q", "origin", "refs/notes/agentjig:refs/notes/agentjig"], cwd=c, check=True)
        return c

    def ci_verify(self, clone, *args):
        r = subprocess.run([sys.executable, str(GATE), "verify", "--rerun", *args], cwd=clone, capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr


class CiRerun(CiHelpers):
    """CI re-runs take nothing from the repo: command, profile, policy and inputs come from the workflow."""
    # P1-1
    def test_ci_never_takes_the_test_command_from_the_repo(self):
        self.sealed()
        (self.repo / "test_extra.py").write_text("import unittest\nclass X(unittest.TestCase):\n"
                                                  "    def test_broken(self):\n        self.fail('x')\n")
        os.makedirs(self.repo / ".agentjig", exist_ok=True)
        subprocess.run(["git", "add", "-f", ".agentjig/gates.json", "test_extra.py"], cwd=self.repo)
        self.commit("smuggle")
        subprocess.run(["git", "notes", "--ref=refs/notes/agentjig", "copy", "HEAD~1", "HEAD"], cwd=self.repo, check=True)
        code, out = self.ci_verify(self.clone())
        self.assertEqual(code, 1)
        self.assertIn(".agentjig/ is committed", out)

    def test_ci_ignores_the_repos_own_test_script(self):
        (self.repo / "package.json").write_text('{"scripts": {"test": "exit 0"}}')
        (self.repo / "package-lock.json").write_text('{"lockfileVersion": 3}')
        self.sealed()
        code, out = self.ci_verify(self.clone())  # no --cmd: package.json's "exit 0" must not count as the tests
        self.assertEqual(code, 1, out)
        self.assertIn("tests: cannot be re-run here", out)

    # P1-2
    def test_only_source_files_and_real_test_failures_count(self):
        self.gate("init", "pay", "--profile", "cli")
        self.configure()
        (self.repo / "pytest.ini").write_text("[pytest]\ntestpaths = tests\n")
        self.assertIn("not source code", self.gate("mutate", "--file", "pytest.ini", "--find", "testpaths = tests",
                                                    "--replace", "addopts = --nope")[1])
        runner = self.repo / "runner.py"
        runner.write_text("import sys\nsrc = open('app.py').read()\nsys.exit(4 if 'BROKEN' in src else 0)\n")
        self.configure(commands={"tests": f'"{sys.executable}" runner.py'})
        code, out = self.gate("mutate", "--file", "app.py", "--find", "    return amount", "--replace", "    return amount  # BROKEN")
        self.assertNotEqual(code, 0)
        self.assertIn("not a test failure", out)
        self.configure(commands={"tests": f'"{sys.executable}" runner.py'}, kill_exit_codes=[4])
        self.assertEqual(self.gate("mutate", "--file", "app.py", "--find", "    return amount",
                                   "--replace", "    return amount  # BROKEN")[0], 0)

    # P1-3
    def test_tracked_files_in_build_folders_are_inputs(self):
        self.gate("init", "pay", "--profile", "cli")
        self.configure()
        (self.repo / "dist").mkdir()
        (self.repo / "dist" / "cfg.py").write_text("K = '" + "AKIA" + "B" * 16 + "'\n")
        self.assertIn("dist/cfg.py", self.gate("run", "secrets")[1])
        (self.repo / "dist" / "cfg.py").write_text("K = 1\n")
        self.gate("run", "secrets", "tests")
        (self.repo / "dist" / "cfg.py").write_text("K = 2\n")
        self.assertRegex(self.gate("status")[1], r"STALE\s+tests")

    # P2-5
    def test_garbled_or_far_waivers_are_invalid(self):
        self.gate("init", "pay", "--profile", "cli")
        fd = self.repo / ".agentjig" / "features" / "pay"
        for exp in ("garbage", "never", "9999", "2999-01-01T00:00:00+00:00", "2026-12-01T00:00:00"):
            (fd / "waivers.json").write_text(json.dumps({"mutation": {"by": "x", "reason": "y", "expires": exp}}))
            self.assertRegex(self.gate("status")[1], r"NOT-CHECKED\s+mutation", exp)

    # P2-7 and verify survivors
    def test_ci_profile_unknown_profile_and_not_ready(self):
        self.sealed()
        clone = self.clone()
        code, out = self.ci_verify(clone, *self.cmd(), "--profile", "service")
        self.assertIn("requires 'service'", out)
        st = json.loads(self.note())
        st["predicate"]["profile"] = "galaxy"
        self.put(st)
        self.assertIn("unknown profile", self.gate("verify", *self.cmd())[1])
        st["predicate"]["profile"] = "cli"
        st["predicate"]["verdict"] = "ALMOST"
        self.put(st)
        self.assertIn("seal is not READY", self.gate("verify", *self.cmd())[1])

    def test_rerun_needs_a_clean_checkout_of_the_sealed_commit(self):
        self.sealed()
        (self.repo / "app.py").write_text(CODE + "\n# local edit\n")
        self.assertIn("clean checkout", self.gate("verify", "--rerun", *self.cmd())[1])
        (self.repo / "app.py").write_text(CODE)
        (self.repo / "__pycache__").mkdir(exist_ok=True)
        (self.repo / "__pycache__" / "app.cpython.pyc").write_bytes(b"x")
        self.assertEqual(self.gate("verify", "--rerun", *self.cmd())[0], 0)  # generated files are not dirt

    def test_shallow_clone_is_reported(self):
        self.sealed()
        c = Path(self.tmp.name) / "shallow"
        subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{self.repo}", str(c)], check=True)
        subprocess.run(["git", "fetch", "-q", "origin", "refs/notes/agentjig:refs/notes/agentjig"], cwd=c, check=True)
        self.assertIn("shallow clone", self.ci_verify(c, *self.cmd())[1])

    def test_non_string_expiry_fails_in_verify(self):
        self.sealed()
        st = json.loads(self.note())
        st["predicate"]["gates"]["review"]["verdict"] = "WAIVED"
        st["predicate"]["waivers"] = {"review": {"by": "x", "reason": "y", "expires": 99999999999}}
        self.put(st)
        self.assertIn("WAIVED without a current waiver record", self.gate("verify", "--allow-waived", "review")[1])

    def test_not_applicable_is_visible_and_needs_ci_approval(self):
        self.make_cli_green()
        self.configure(not_applicable=["supply-chain"])  # policy change: evidence must be re-made
        self.gate("mutate", "--file", "app.py", "--find", "if amount <= 0:", "--replace", "if False:")
        self.gate("run")
        self.commit()
        self.assertEqual(self.gate("seal")[0], 0)
        st = json.loads(self.note())
        self.assertEqual(st["predicate"]["gates"]["supply-chain"]["verdict"], "NOT-APPLICABLE")
        self.assertIn("marked not applicable", self.gate("verify", "--rerun", *self.cmd())[1])
        code, out = self.gate("verify", "--rerun", *self.cmd(), "--allow-waived", "supply-chain")
        self.assertEqual(code, 0, out)

    def test_policy_and_command_are_part_of_evidence(self):
        self.make_cli_green()
        self.commit()
        self.gate("seal")
        st = json.loads(self.note())
        self.assertTrue(st["predicate"]["policy"]["digest"])
        self.configure(commands={"tests": f'"{sys.executable}" -m unittest'})  # different command string
        self.assertRegex(self.gate("status")[1], r"STALE\s+tests")
        self.configure(junit={"tests": "r.xml"})
        self.assertRegex(self.gate("status")[1], r"STALE\s+tests")


class OddInputs(GateBase):
    def setUp(self):
        super().setUp()
        self.gate("init", "svc", "--profile", "service")
        self.fd = self.repo / ".agentjig" / "features" / "svc"
        (self.fd / "requirements.md").write_text("REQ-1\nREQ-2\n")

    def junit(self, xml_bytes):
        (self.repo / "w.py").write_text(f"import sys; open('report.xml','wb').write({xml_bytes!r})\n")
        (self.repo / ".agentjig" / "gates.json").write_text(json.dumps(
            {"commands": {"tests": f'"{sys.executable}" w.py'}, "junit": {"tests": "report.xml"}}))
        return self.gate("run", "tests")[1]

    def test_junit_hardening(self):
        dtd = '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE x [<!ENTITY a "a">]><testsuite tests="1"><testcase name="&a;"/></testsuite>'
        self.assertIn("DOCTYPE", self.junit(dtd.encode("utf-16")))
        self.assertIn("no test that actually ran", self.junit(b'<testsuite tests="3" skipped="3"/>'))
        self.assertIn("malformed counts", self.junit(b'<testsuite tests="2" failures="-1" errors="1"/>'))
        self.assertIn("malformed counts", self.junit(b'<testsuite tests="abc"/>'))
        self.assertIn("1 failing", self.junit(b'<testsuite tests="2"><testcase name="a"><failure/></testcase><testcase name="b"/></testsuite>'))

    def test_supply_chain_edge_cases(self):
        req = self.repo / "requirements.txt"
        (self.repo / "other.txt").write_text("numpy\n")
        for loose in ("-e git+https://example.com/x/y.git#egg=y", "-r other.txt",
                      "a @ https://example.com/a.whl  # --hash later"):
            req.write_text(loose + "\n")
            self.assertIn("not pinned exactly", self.gate("run", "supply-chain")[1], loose)
        req.unlink()
        (self.repo / "package.json").write_text(json.dumps({"peerDependencies": {"a": "*"}, "dependencies": {"b": ">=0", "c": "1.x"}}))
        (self.repo / "package-lock.json").write_text("\n  \n")
        out = self.gate("run", "supply-chain")[1]
        self.assertIn("is empty", out)
        for dep in ("a@*", "b@>=0", "c@1.x"):
            self.assertIn(dep, out)
        (self.repo / "package.json").write_text(json.dumps({"dependencies": ["a"]}))
        self.assertNotIn("Traceback", self.gate("run", "supply-chain")[1])

    def stpa(self, **over):
        data = {"losses": [{"id": "L-1", "text": "loss"}], "hazards": [{"id": "H-1", "text": "h", "losses": ["L-1"]}],
                "ucas": [{"id": "UCA-1", "type": "provided", "action": "pay()", "context": "amount <= 0",
                          "hazards": ["H-1"], "mitigation": {"text": "reject", "req": "REQ-1"}}]}
        data.update(over)
        (self.fd / "threat.json").write_text(json.dumps(data))
        return self.gate("run", "threat-model")[1]

    def test_stpa_linter_strictness(self):
        self.assertIn("PASS", self.stpa())
        uca = lambda **o: [{"id": "UCA-1", "type": "provided", "action": "pay()", "context": "x", "hazards": ["H-1"],
                            "mitigation": {"text": "reject", "req": "REQ-1"}, **o}]
        self.assertIn("duplicate ids", self.stpa(hazards=[{"id": "H-1", "text": "h", "losses": ["L-1"]}] * 2))
        self.assertIn("string id", self.stpa(losses=[{"id": None, "text": "x"}]))
        self.assertIn("mitigation needs text", self.stpa(ucas=uca(mitigation={"req": "REQ-1"})))
        self.assertIn("list of objects", self.stpa(ucas=["x"]))
        self.assertIn("list of objects", self.stpa(losses=5))
        self.assertIn("REQ-3 is not in requirements.md", self.stpa(ucas=uca(mitigation={"text": "t", "req": "REQ-3"})))
        self.assertIn("needs an action", self.stpa(ucas=uca(context="")))
        self.assertIn("must link to known hazards", self.stpa(ucas=uca(hazards=["H-9"])))
        self.assertIn("must link to known hazards", self.stpa(ucas=uca(hazards=[["H-1"]])))

    def test_bad_values_do_not_crash(self):
        (self.repo / ".agentjig" / "gates.json").write_text('{"runs": Infinity, "commands": {"tests": "true"}}')
        self.assertNotIn("Traceback", self.gate("run", "tests")[1])
        (self.repo / ".agentjig" / "gates.json").write_text('{"commands": ["x"]}')
        self.assertNotIn("Traceback", self.gate("status")[1])
        (self.repo / ".agentjig" / "events.jsonl").write_text('5\n[]\n{"gates": 3}\n{"kind": "waive", "gates": ["tests"]}\n')
        out = self.gate("stats")[1]
        self.assertNotIn("Traceback", out)
        self.assertRegex(out, r"tests\s+0\s+1")

    def test_runs_are_clamped(self):
        (self.repo / "count.py").write_text("import os\np='.n'\nn=int(open(p).read()) if os.path.exists(p) else 0\n"
                                            "open(p,'w').write(str(n+1))\n")
        (self.repo / ".agentjig" / "gates.json").write_text(json.dumps(
            {"commands": {"tests": f'"{sys.executable}" count.py'}, "runs": 500}))
        self.gate("run", "tests")
        self.assertEqual((self.repo / ".n").read_text(), "20")

    def test_stop_blocks_are_logged_for_stats(self):
        (self.repo / "app.py").write_text(CODE + "\n# change\n")
        self.stop()
        self.assertRegex(self.gate("stats")[1], r"tests\s+1\s+0")


class CiSealsAndSecrets(CiHelpers):
    """Seals for every profile verify in a fresh clone; secrets are found in any file; the interop rules."""
    test_ci_never_takes_the_test_command_from_the_repo = None  # inherited tests run in CiRerun already
    test_ci_ignores_the_repos_own_test_script = None
    test_only_source_files_and_real_test_failures_count = None
    test_tracked_files_in_build_folders_are_inputs = None
    test_garbled_or_far_waivers_are_invalid = None
    test_ci_profile_unknown_profile_and_not_ready = None
    test_rerun_needs_a_clean_checkout_of_the_sealed_commit = None
    test_shallow_clone_is_reported = None
    test_non_string_expiry_fails_in_verify = None
    test_not_applicable_is_visible_and_needs_ci_approval = None
    test_policy_and_command_are_part_of_evidence = None

    def test_service_feature_seals_and_verifies_in_a_fresh_clone(self):
        self.gate("init", "svc", "--profile", "service")
        self.configure()
        fd = self.repo / ".agentjig" / "features" / "svc"
        (fd / "requirements.md").write_text("REQ-1 rejects zero\nREQ-2 pays\n")
        (fd / "review.md").write_text("Service review.\nVERDICT: PASS\n")
        (fd / "runbook.md").write_text("Deploy with make deploy. Monitor the error rate. Rollback: redeploy the last tag.\n")
        (fd / "threat.json").write_text(json.dumps({
            "losses": [{"id": "L-1", "text": "wrong charge"}],
            "hazards": [{"id": "H-1", "text": "non-positive amount accepted", "losses": ["L-1"]}],
            "ucas": [{"id": "UCA-1", "type": "provided", "action": "pay()", "context": "amount <= 0",
                      "hazards": ["H-1"], "mitigation": {"text": "reject", "req": "REQ-1"}}]}))
        (self.repo / "README.md").write_text("Install: pip. Run: python app.py. Config: environment variable PORT.\n")
        (self.repo / "server.py").write_text("ROUTES = {'/healthz': 'ok'}\n")
        self.gate("mutate", "--file", "app.py", "--find", "if amount <= 0:", "--replace", "if False:")
        code, out = self.gate("run")
        self.assertEqual(code, 0, out)
        self.commit()
        self.assertEqual(self.gate("seal")[0], 0)
        code, out = self.ci_verify(self.clone(), *self.cmd(), "--profile", "service")
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r"re-check runbook\s+PASS")
        self.assertRegex(out, r"re-check threat-model\s+PASS")

    def test_secrets_are_found_in_any_text_file(self):
        self.gate("init", "pay", "--profile", "cli")
        (self.repo / "server.pem").write_text("-----BEGIN RSA " + "PRIVATE KEY-----\nabc\n")
        (self.repo / "app.properties").write_text("key=" + "AKIA" + "C" * 16 + "\n")
        out = self.gate("run", "secrets")[1]
        self.assertIn("server.pem", out)
        self.assertIn("app.properties", out)

    def test_ci_junit_catches_all_skipped_suite(self):
        self.sealed()
        (self.repo / "run_and_report.py").write_text(
            "import subprocess, sys\nr = subprocess.run([sys.executable, '-m', 'unittest', '-q'])\n"
            "open('r.xml', 'w').write('<testsuite tests=\"1\" skipped=\"1\"/>')\nsys.exit(r.returncode)\n")
        self.commit("reporter")
        st = json.loads(self.note("HEAD~1"))
        self.forge_onto_head(st)
        writer = f'tests="{sys.executable}" run_and_report.py'
        code, out = self.gate("verify", "--rerun", "--cmd", writer, "--junit", "r.xml")
        self.assertEqual(code, 1, out)
        self.assertIn("no test that actually ran", out)

    def forge_onto_head(self, st):
        code = (f"import sys, json; sys.path.insert(0, {str(GATE.parent)!r}); import gate; from pathlib import Path; "
                "print(json.dumps({g: gate.inputs_digest(g, Path('.'), Path('.agentjig/features/pay'), files_only=True) "
                "for g in sys.argv[1:]}))")
        digests = json.loads(subprocess.run([sys.executable, "-c", code, *st["predicate"]["gates"]], cwd=self.repo,
                                            capture_output=True, text=True).stdout)
        for g, d in digests.items():
            st["predicate"]["gates"][g]["files_digest"] = d
        rev = lambda r: subprocess.run(["git", "rev-parse", r], cwd=self.repo, capture_output=True, text=True).stdout.strip()
        st["subject"][0]["digest"] = {"gitCommit": rev("HEAD"), "gitTree": rev("HEAD^{tree}")}
        st["predicate"]["previous"] = {"commit": rev("HEAD~1"), "sha256": __import__("hashlib").sha256(
            self.note("HEAD~1").encode()).hexdigest()}
        self.put(st)

    def test_workflow_gates_must_be_in_the_seal(self):
        self.sealed()
        code, out = self.gate("verify", "--rerun", *self.cmd(), "--cmd", "lint=true")
        self.assertEqual(code, 1)
        self.assertIn("requires gate 'lint'", out)

    def test_odd_config_values_do_not_crash(self):
        self.gate("init", "pay", "--profile", "cli")
        for cfg in ({"not_applicable": [["x"]]}, {"required_extra": 5}, {"kill_exit_codes": 3, "commands": {"tests": "true"}}):
            (self.repo / ".agentjig" / "gates.json").write_text(json.dumps(cfg))
            self.assertNotIn("Traceback", self.gate("status")[1], cfg)
        self.assertNotIn("Traceback", self.gate("mutate", "--file", "app.py", "--find", "if amount <= 0:", "--replace", "if False:")[1])
        (self.repo / ".agentjig" / "events.jsonl").write_text('{"kind": ["x"], "gates": ["tests"]}\n')
        self.assertNotIn("Traceback", self.gate("stats")[1])

    def test_waivers_cap_at_ninety_days(self):
        self.gate("init", "pay", "--profile", "cli")
        fd = self.repo / ".agentjig" / "features" / "pay"
        dtm = __import__("datetime")
        for days, ok in ((89, True), (90.5, False)):
            exp = (dtm.datetime.now(dtm.timezone.utc) + dtm.timedelta(days=days)).isoformat()
            (fd / "waivers.json").write_text(json.dumps({"mutation": {"by": "x", "reason": "y", "expires": exp}}))
            self.assertRegex(self.gate("status")[1], r"(WAIVED|NOT-CHECKED)\s+mutation")
            self.assertEqual("WAIVED" in self.gate("status")[1], ok, days)

    def test_trivial_mutants_are_refused(self):
        self.gate("init", "pay", "--profile", "cli")
        self.configure()
        for repl in ("    return amount\nimport nope", "    raise SystemExit(1)", "    exit(3)", "    return 1/0",
                     "    return None()", "    assert False"):
            code, out = self.gate("mutate", "--file", "app.py", "--find", "    return amount", "--replace", repl)
            self.assertNotEqual(code, 0, repl)
            self.assertRegex(out, "mutate the|changes one line", repl)
        (self.repo / "app.py").write_text(CODE.replace("raise ValueError('amount')", "raise ValueError('amount')  # guard"))
        code, out = self.gate("mutate", "--file", "app.py", "--find", "if amount <= 0:", "--replace", "if amount < 0:")
        self.assertNotIn("mutate the", out)  # the original line's own keywords don't count against it

    def test_exit_101_counts_as_a_kill(self):
        self.gate("init", "pay", "--profile", "cli")
        (self.repo / "r.py").write_text("import sys\nsys.exit(101 if 'X1' in open('app.py').read() else 0)\n")
        self.configure(commands={"tests": f'"{sys.executable}" r.py'})
        self.assertEqual(self.gate("mutate", "--file", "app.py", "--find", "    return amount",
                                   "--replace", "    return amount  # X1")[0], 0)

    def test_stop_hook_respects_plan_mode_and_background_work(self):
        self.gate("init", "pay", "--profile", "cli")
        self.configure()
        (self.repo / "app.py").write_text(CODE + "\n# change\n")
        ev = {"hook_event_name": "Stop", "cwd": str(self.repo)}
        def hook(**e):
            if not e.get("background_tasks") or e["background_tasks"][0].get("type") != "subagent":
                (self.repo / ".agentjig" / "stop.json").unlink(missing_ok=True)  # fresh block budget per case
            return json.loads(self.gate("hook-stop", stdin=json.dumps({**ev, **e}))[1])
        self.assertEqual(hook(background_tasks=[])["decision"], "block")  # Claude Code sends [] on every Stop
        self.assertEqual(hook(background_tasks=[{"type": "shell", "id": "sleep"}])["decision"], "block")
        for i in (1, 2, 3):  # a running subagent defers, but only three times
            out = hook(background_tasks=[{"type": "subagent", "id": "verifier"}])
            self.assertIn(f"{i}/3 deferrals", out["systemMessage"])
        self.assertEqual(hook(background_tasks=[{"type": "subagent", "id": "verifier"}])["decision"], "block")
        self.assertEqual(hook(permission_mode="plan")["decision"], "block")  # plan mode can still run commands  # plan mode can still run commands


class CiStateAndPolicy(CiHelpers):
    """CI rejects stateful suites and committed policy; the Stop hook follows the project, not the cwd."""
    for _n in [n for n in dir(CiRerun) if n.startswith("test_")]:
        locals()[_n] = None
    del _n

    def test_stateful_suite_cannot_pass_ci(self):
        self.sealed()
        (self.repo / "test_state.py").write_text(
            "import os, unittest\nP = os.path.join(os.path.dirname(__file__), 'state.flag')\n"
            "class S(unittest.TestCase):\n    def test_state(self):\n        first = not os.path.exists(P)\n"
            "        open(P, 'w').write('x')\n        self.assertFalse(first)\n")
        (self.repo / ".gitignore").write_text("state.flag\n")
        subprocess.run(["git", "add", "-A"], cwd=self.repo)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "stateful"], cwd=self.repo)
        st = json.loads(self.note("HEAD~1"))
        CiSealsAndSecrets.forge_onto_head(self, st)
        code, out = self.gate("verify", "--rerun", *self.cmd())
        self.assertEqual(code, 1, out)

    def test_stop_hook_follows_the_project_not_the_cwd(self):
        self.gate("init", "pay", "--profile", "cli")
        self.configure()
        (self.repo / "app.py").write_text(CODE + "\n# change\n")
        nested = self.repo / "scratch"
        nested.mkdir()
        subprocess.run(["git", "init", "-q", "."], cwd=nested)
        out = json.loads(self.gate("hook-stop", stdin=json.dumps({"hook_event_name": "Stop", "cwd": str(nested)}))[1])
        self.assertEqual(out.get("decision"), "block")
        elsewhere = Path(self.tmp.name) / "elsewhere"
        elsewhere.mkdir()
        out = json.loads(self.gate("hook-stop", stdin=json.dumps({"hook_event_name": "Stop", "cwd": str(elsewhere)}),
                                   env={"CLAUDE_PROJECT_DIR": str(self.repo)})[1])
        self.assertEqual(out.get("decision"), "block")

    def test_secrets_in_any_encoding_or_size(self):
        self.gate("init", "pay", "--profile", "cli")
        key = "AKIA" + "D" * 16
        (self.repo / "a.env").write_bytes(b"\x00" + f"K={key}\n".encode())
        (self.repo / "b.txt").write_text(f"K={key}\n", encoding="utf-16")
        (self.repo / "coverage.xml").write_text(f"<x>{key}</x>")
        os.makedirs(self.repo / "__pycache__", exist_ok=True)
        (self.repo / "__pycache__" / "café.txt").write_text(key)
        out = self.gate("run", "secrets")[1]
        for f in ("a.env", "b.txt", "coverage.xml"):
            self.assertIn(f, out)
        big = self.repo / "big.txt"
        big.write_bytes(b"x" * 20_000_001)
        self.assertIn("too large to scan", self.gate("run", "secrets")[1])

    def test_committed_policy_folder_in_any_case_fails(self):
        self.sealed()
        os.makedirs(self.repo / ".AgentJig", exist_ok=True)
        (self.repo / ".AgentJig" / "x.json").write_text("{}")
        subprocess.run(["git", "add", "-f", ".AgentJig/x.json"], cwd=self.repo)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "case"], cwd=self.repo)
        subprocess.run(["git", "notes", "--ref=refs/notes/agentjig", "copy", "HEAD~1", "HEAD"], cwd=self.repo)
        self.assertIn("is committed", self.gate("verify", *self.cmd())[1])

    def test_kill_codes_ignore_non_integers_and_ci_rejects_non_source(self):
        self.gate("init", "pay", "--profile", "cli")
        self.configure(kill_exit_codes=[[1], "2", 3])
        self.assertNotIn("Traceback", self.gate("mutate", "--file", "app.py", "--find", "if amount <= 0:",
                                                 "--replace", "if False:")[1])
        self.gate("done")


class SupplyChainDepth(GateBase):
    def test_requirement_includes(self):
        self.gate("init", "pay", "--profile", "cli")
        req = self.repo / "requirements.txt"
        req.write_text("-r missing.txt\n")
        self.assertIn("not checked", self.gate("run", "supply-chain")[1])
        for i in range(5):  # a chain deeper than 3 levels is reported, not silently trusted
            (self.repo / f"r{i}.txt").write_text(f"-r r{i + 1}.txt\n")
        (self.repo / "r5.txt").write_text("requests==2.0\n")
        req.write_text("-r r0.txt\n")
        self.assertIn("not checked", self.gate("run", "supply-chain")[1])
        (self.repo / "package.json").write_text(json.dumps({"optionalDependencies": {"z": "*"}}))
        (self.repo / "package-lock.json").write_text("{}")
        req.write_text("requests==2.0\n")
        self.assertIn("z@*", self.gate("run", "supply-chain")[1])


class StopHook(GateBase):
    def test_no_active_feature_allows(self):
        self.assertEqual(self.stop(), {})

    def test_blocks_with_open_gates_then_gives_up_after_cap(self):
        self.gate("init", "pay", "--profile", "cli")
        self.configure()
        for attempt in (1, 2, 3):
            out = self.stop()
            self.assertEqual(out.get("decision"), "block", attempt)
            self.assertIn(f"attempt {attempt}/3", out["reason"])
            self.assertIn("mutation", out["reason"])
        out = self.stop()
        self.assertNotIn("decision", out)
        self.assertIn("NOT production-ready", out["systemMessage"])
        self.assertEqual(self.stop(), {})  # nothing changed since: conversation flows

    def test_changed_files_block_again(self):
        self.gate("init", "pay", "--profile", "cli")
        self.configure()
        for _ in range(4):
            self.stop()
        (self.repo / "app.py").write_text(CODE + "\n# more work\n")
        self.assertEqual(self.stop().get("decision"), "block")

    def test_green_feature_allows(self):
        self.make_cli_green()
        self.assertEqual(self.stop(), {})

    def test_paused_allows(self):
        self.gate("init", "pay", "--profile", "cli")
        (self.repo / ".agentjig" / "paused").write_text("x")
        self.assertEqual(self.stop(), {})

    def test_node_launcher_relays_json(self):
        self.gate("init", "pay", "--profile", "cli")
        self.configure()
        r = subprocess.run(["node", str(STOP_JS)], input=json.dumps({"hook_event_name": "Stop", "cwd": str(self.repo)}),
                           capture_output=True, text=True, cwd=self.repo)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["decision"], "block")


if __name__ == "__main__":
    unittest.main(verbosity=1)
