import os
import re
import unittest

from tests.helpers import ROOT, gate


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


class DocsTests(unittest.TestCase):
    def test_readme_links_resolve(self):
        for target in re.findall(r"\]\(((?!https?://)[^)#]+)", read("README.md")):
            with self.subTest(target):
                self.assertTrue(os.path.exists(os.path.join(ROOT, target)), target)

    def test_every_adr_is_linked_from_the_readme(self):
        for name in os.listdir(os.path.join(ROOT, "docs", "decisions")):
            with self.subTest(name):
                self.assertIn("docs/decisions/" + name, read("README.md"))

    def test_every_rule_and_lint_check_is_documented(self):
        doc = read("docs", "rules.md")
        for rid in gate.policy_rule_ids():
            with self.subTest(rid):
                self.assertIn("`%s`" % rid, doc)
        for cid in gate.kube_linter_checks(os.path.join(ROOT, ".kube-linter.yaml")):
            with self.subTest(cid):
                self.assertIn("`%s`" % cid, doc)

    def test_readme_numbers_match_reality(self):
        readme = read("README.md")
        total = sum(len(gate.fixture_files(g)) for g in ("pass", "fail/policy", "fail/lint", "fail/schema"))
        self.assertIn("the %d fixtures" % total, readme)
        exemptable = gate.exemptable_rule_ids()
        self.assertIn("%s Rego rules" % {7: "seven"}.get(len(exemptable), "?"), readme)
        checks = gate.kube_linter_checks(os.path.join(ROOT, ".kube-linter.yaml"))
        self.assertIn("%s structural checks" % {6: "six"}.get(len(checks), "?"), readme)

    def test_readme_names_the_pinned_tool_versions(self):
        script = read("scripts", "install-tools.sh")
        versions = dict(re.findall(r'^(CONFTEST|KUBECONFORM|KUBE_LINTER)_VERSION="([^"]+)"', script, re.M))
        readme = read("README.md")
        for name, label in (("CONFTEST", "conftest"), ("KUBECONFORM", "kubeconform"), ("KUBE_LINTER", "kube-linter")):
            with self.subTest(name):
                self.assertIn("%s %s" % (label, versions[name]), readme)

    def test_makefile_targets_used_by_ci_exist(self):
        makefile = read("Makefile")
        for target in re.findall(r"run: make ([a-z-]+)", read(".github", "workflows", "ci.yml")):
            with self.subTest(target):
                self.assertRegex(makefile, r"(?m)^%s:" % target)


class CiTests(unittest.TestCase):
    def test_actions_are_pinned_to_major_versions(self):
        for path in (os.path.join(".github", "workflows", "ci.yml"), os.path.join("examples", "consumer-workflow.yml")):
            text = read(path)
            with self.subTest(path):
                self.assertIn("actions/checkout@v5", text)
                self.assertNotRegex(text, r"uses: [^\n@]+(@main|@master)\b")

    def test_install_script_verifies_every_download(self):
        script = read("scripts", "install-tools.sh")
        self.assertEqual(script.count("sha256sum -c"), 2)  # one in verify_listed, one for kube-linter
        self.assertEqual(script.count("verify_listed \""), 2)
        self.assertIn("set -euo pipefail", script)


class PolicySourceTests(unittest.TestCase):
    def test_every_rule_in_the_rego_has_a_unit_test(self):
        tests = read("policy", "main_test.rego")
        for rid in gate.policy_rule_ids():
            with self.subTest(rid):
                self.assertIn('"%s"' % rid, tests)

    def test_rego_files_use_the_v1_import_and_one_package(self):
        for name in os.listdir(os.path.join(ROOT, "policy")):
            text = read("policy", name)
            with self.subTest(name):
                self.assertIn("package main\n", text)
                self.assertIn("import rego.v1", text)

    def test_every_deny_message_carries_a_rule_id_prefix(self):
        for name in ("main.rego", "exemptions.rego"):
            text = read("policy", name)
            msgs = re.findall(r'msg := sprintf\("([^"]*)"', text)
            self.assertTrue(msgs)
            for m in msgs:
                with self.subTest(m[:40]):
                    self.assertRegex(m, r"^\[[a-z0-9-]+\] ")


if __name__ == "__main__":
    unittest.main()
