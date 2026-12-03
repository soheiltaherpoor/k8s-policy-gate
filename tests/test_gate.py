import os
import shutil
import tempfile
import unittest

from tests.helpers import ROOT, WithFakes, gate


class CollectTests(unittest.TestCase):
    def test_walks_directories_and_filters_by_extension(self):
        with tempfile.TemporaryDirectory() as d:
            for rel in ("a.yaml", "sub/b.yml", "sub/c.json", "sub/d.txt", ".git/e.yaml", "node_modules/f.yaml"):
                os.makedirs(os.path.dirname(os.path.join(d, rel)), exist_ok=True)
                open(os.path.join(d, rel), "w").close()
            got = [os.path.relpath(f, d) for f in gate.collect([d])]
        self.assertEqual(got, ["a.yaml", os.path.join("sub", "b.yml"), os.path.join("sub", "c.json")])

    def test_excludes_match_paths_and_file_names(self):
        with tempfile.TemporaryDirectory() as d:
            for rel in ("a.yaml", "values.yaml", "charts/x.yaml"):
                os.makedirs(os.path.dirname(os.path.join(d, rel)), exist_ok=True)
                open(os.path.join(d, rel), "w").close()
            got = [os.path.relpath(f, d) for f in gate.collect([d], ["values.yaml", os.path.join(d, "charts", "*")])]
        self.assertEqual(got, ["a.yaml"])

    def test_missing_path(self):
        with self.assertRaises(FileNotFoundError):
            gate.collect(["/no/such/path"])


class ParsingTests(unittest.TestCase):
    def write(self, text):
        fh = tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False)
        fh.write(text)
        fh.close()
        self.addCleanup(os.unlink, fh.name)
        return fh.name

    def test_expect_lines(self):
        self.assertEqual(gate.parse_expect(self.write("# expect: none\nkind: Pod\n")), set())
        self.assertEqual(gate.parse_expect(self.write("# expect: a-b, c-d\n# note\nkind: Pod\n")), {"a-b", "c-d"})
        self.assertEqual(gate.parse_expect(self.write("# a note\n# expect: x\nkind: Pod\n")), {"x"})
        self.assertIsNone(gate.parse_expect(self.write("kind: Pod\n# expect: late\n")))
        self.assertIsNone(gate.parse_expect(self.write("# only a comment\n")))

    def test_rule_id_prefix(self):
        self.assertEqual(gate.rule_id("[no-latest-tag] Deployment/web: x"), "no-latest-tag")
        self.assertEqual(gate.rule_id("something else"), "unlabelled")

    def test_kube_linter_include_list(self):
        text = "checks:\n  doNotAutoAddDefaults: true\n  include:\n    - one\n    # skip\n    - \"two\"  # why\n  exclude:\n    - three\n"
        path = self.write(text)
        self.assertEqual(gate.kube_linter_checks(path), ["one", "two"])

    def test_checks_found_in_output(self):
        text = 'x (check: dangling-service, remediation: y)\n{"Check": "env-var-secret"}'
        self.assertEqual(gate.lint_checks_in(text), {"dangling-service", "env-var-secret"})


class CheckCommandTests(WithFakes):
    def test_clean_files_pass_all_three_tools(self):
        code, out = self.gate("check", "fixtures/pass")
        self.assertEqual(code, 0)
        for tool in ("kubeconform", "kube-linter", "conftest"):
            self.assertIn("PASS %s" % tool, out)

    def test_a_policy_violation_fails_and_is_named(self):
        code, out = self.gate("check", "fixtures/fail/policy/no-hostpath.yaml")
        self.assertEqual(code, 1)
        self.assertIn("FAIL conftest", out)
        self.assertIn("[no-hostpath]", out)

    def test_a_lint_finding_fails(self):
        code, out = self.gate("check", "fixtures/fail/lint/dangling-service.yaml")
        self.assertEqual(code, 1)
        self.assertIn("FAIL kube-linter", out)
        self.assertIn("check: dangling-service", out)

    def test_a_schema_error_fails(self):
        code, out = self.gate("check", "fixtures/fail/schema/wrong-type.yaml")
        self.assertEqual(code, 1)
        self.assertIn("FAIL kubeconform", out)

    def test_skip_leaves_a_tool_out(self):
        code, out = self.gate("check", "fixtures/fail/policy/no-hostpath.yaml", "--skip", "conftest")
        self.assertEqual(code, 0)
        self.assertNotIn("conftest", out)

    def test_exclude(self):
        code, out = self.gate("check", "fixtures/fail", "--exclude", "*/fail/*")
        self.assertEqual(code, 2)
        self.assertIn("no manifest files", out)

    def test_missing_path_and_empty_directory(self):
        code, out = self.gate("check", "/no/such/dir")
        self.assertEqual((code, "no such file" in out), (2, True))
        with tempfile.TemporaryDirectory() as d:
            code, out = self.gate("check", d)
        self.assertEqual((code, "no manifest files" in out), (2, True))

    def test_the_kubernetes_version_and_schema_locations_reach_kubeconform(self):
        seen = []
        real = gate.run

        def spy(cmd):
            seen.append(cmd)
            return real(cmd)

        gate.run = spy
        try:
            self.gate("check", "fixtures/pass/pod.yaml", "--k8s-version", "1.30.0", "--schema-location", "crds/{{.Group}}.json",
                      "--ignore-missing-schemas")
        finally:
            gate.run = real
        cmd = next(c for c in seen if c[0] == "kubeconform")
        self.assertEqual(cmd[cmd.index("-kubernetes-version") + 1], "1.30.0")
        self.assertIn("crds/{{.Group}}.json", cmd)
        self.assertIn("-ignore-missing-schemas", cmd)
        self.assertIn("-strict", cmd)
        self.assertEqual(cmd[cmd.index("-skip") + 1], "Kustomization")


class NoToolsTests(WithFakes):
    use_fakes = False

    def test_missing_tools_exit_2_with_a_pointer(self):
        code, out = self.gate("check", "fixtures/pass")
        self.assertEqual(code, 2)
        self.assertIn("install-tools.sh", out)

    def test_fixtures_also_exit_2(self):
        code, out = self.gate("fixtures")
        self.assertEqual(code, 2)


class FixturesCommandTests(WithFakes):
    def test_consistent_tools_pass_the_suite(self):
        code, out = self.gate("fixtures")
        self.assertEqual(code, 0, out)
        self.assertIn("OK:", out)
        self.assertIn("9 rules", out)

    def test_rules_command(self):
        code, out = self.gate("rules")
        self.assertEqual(code, 0)
        self.assertIn("no-latest-tag", out.split())


class FixtureFailureModes(WithFakes):
    def expect_failure(self, mode, *needles):
        os.environ["FAKE_MODE"] = mode
        code, out = self.gate("fixtures")
        self.assertEqual(code, 1, out)
        for n in needles:
            self.assertIn(n, out)

    def test_extra_rule_reported_on_a_fail_fixture(self):
        self.expect_failure("conftest-extra", "expected rules", "no-hostpath")

    def test_policy_flags_a_pass_fixture(self):
        self.expect_failure("conftest-flags-pass", "should pass the policies")

    def test_garbage_from_conftest(self):
        self.expect_failure("conftest-garbage", "did not return JSON")

    def test_lint_flags_a_pass_fixture(self):
        self.expect_failure("lint-flags-pass", "should pass kube-linter")

    def test_lint_flags_a_policy_fixture(self):
        self.expect_failure("lint-flags-policy", "should be clean for kube-linter")

    def test_a_lint_fixture_that_lints_clean(self):
        self.expect_failure("lint-quiet", "expected kube-linter checks")

    def test_a_schema_fixture_that_is_accepted(self):
        self.expect_failure("schema-accepts", "should fail schema validation")

    def test_a_pass_fixture_that_is_schema_invalid(self):
        self.expect_failure("pass-invalid", "must be valid Kubernetes objects")


class CoverageTests(unittest.TestCase):
    def test_the_repository_is_fully_covered(self):
        self.assertEqual(gate.coverage_problems(), [])

    def copy_repo(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        for name in ("policy", "fixtures", ".kube-linter.yaml"):
            src = os.path.join(ROOT, name)
            (shutil.copytree if os.path.isdir(src) else shutil.copy)(src, os.path.join(d, name))
        return d

    def test_a_rule_without_a_fixture_is_reported(self):
        d = self.copy_repo()
        for f in os.listdir(os.path.join(d, "fixtures", "fail", "policy")):
            if f.startswith("no-hostpath"):
                os.unlink(os.path.join(d, "fixtures", "fail", "policy", f))
        self.assertIn("rule no-hostpath has no fixture in fixtures/fail/policy", gate.coverage_problems(d))

    def test_a_fixture_without_an_expect_line_is_reported(self):
        d = self.copy_repo()
        path = os.path.join(d, "fixtures", "pass", "pod.yaml")
        with open(path) as fh:
            body = fh.read().split("\n", 1)[1]
        with open(path, "w") as fh:
            fh.write(body)
        self.assertTrue(any("pod.yaml: no '# expect:' line" in p for p in gate.coverage_problems(d)))

    def test_a_lint_check_without_a_fixture_is_reported(self):
        d = self.copy_repo()
        with open(os.path.join(d, ".kube-linter.yaml"), "a") as fh:
            fh.write("    - no-liveness-probe\n")
        self.assertIn("kube-linter check no-liveness-probe has no fixture in fixtures/fail/lint", gate.coverage_problems(d))

    def test_rule_list_out_of_step_with_the_rules_is_reported(self):
        d = self.copy_repo()
        path = os.path.join(d, "policy", "exemptions.rego")
        with open(path) as fh:
            text = fh.read()
        with open(path, "w") as fh:
            fh.write(text.replace('\t"no-hostpath",\n', ""))
        self.assertTrue(any("does not match the rules" in p for p in gate.coverage_problems(d)))


if __name__ == "__main__":
    unittest.main()
