#!/usr/bin/env python3
"""Run kubeconform, kube-linter and conftest over Kubernetes manifests.

    gate.py check PATH...    run the three tools; exit 1 if any of them objects
    gate.py fixtures         prove every rule fires on its fail fixture and stays quiet on the pass fixtures
    gate.py rules            list the policy rule ids

Standard library only. The three tools must be on PATH (scripts/install-tools.sh installs them).
"""
import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXTENSIONS = (".yaml", ".yml", ".json")
DEFAULT_K8S_VERSION = "1.31.0"
INSTALL_HINT = "run scripts/install-tools.sh, or install conftest, kubeconform and kube-linter yourself"

# Rule ids that are not exemptable rules: they police the exemptions themselves.
META_RULES = ("exemption-needs-reason", "unknown-exemption")


class ToolMissing(Exception):
    pass


class Result:
    def __init__(self, tool, ok, detail="", findings=None):
        self.tool = tool
        self.ok = ok
        self.detail = detail
        self.findings = findings or []  # (file, message) pairs


# --- finding files -------------------------------------------------------------------------------

def collect(paths, excludes=()):
    """Every manifest file under the given files and directories, sorted, minus excluded globs."""
    found = []
    for path in paths:
        if os.path.isdir(path):
            for base, dirs, files in os.walk(path):
                dirs[:] = sorted(d for d in dirs if d not in (".git", "node_modules"))
                for name in sorted(files):
                    if name.endswith(EXTENSIONS):
                        found.append(os.path.join(base, name))
        elif os.path.isfile(path):
            found.append(path)
        else:
            raise FileNotFoundError(path)
    keep = []
    for f in found:
        norm = os.path.normpath(f)
        if any(fnmatch.fnmatch(norm, e) or fnmatch.fnmatch(os.path.basename(norm), e) for e in excludes):
            continue
        keep.append(f)
    return sorted(set(keep))


# --- running the tools ---------------------------------------------------------------------------

def run(cmd):
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
    except FileNotFoundError:
        raise ToolMissing("%s is not installed: %s" % (cmd[0], INSTALL_HINT))
    return p.returncode, p.stdout, p.stderr


def rule_id(message):
    m = re.match(r"\s*\[([a-z0-9-]+)\]", message)
    return m.group(1) if m else "unlabelled"


def conftest(files, policy):
    code, out, err = run(["conftest", "test", "--policy", policy, "--output", "json", "--no-color"] + list(files))
    try:
        data = json.loads(out)
    except ValueError:
        return Result("conftest", False, "conftest did not return JSON (exit %d): %s" % (code, (err or out).strip()))
    findings = []
    for item in data if isinstance(data, list) else []:
        for failure in item.get("failures") or []:
            findings.append((item.get("filename", ""), failure.get("msg", "")))
    return Result("conftest", not findings, "", findings)


def kubeconform(files, k8s_version, schema_locations=(), ignore_missing=False):
    cmd = ["kubeconform", "-strict", "-summary", "-kubernetes-version", k8s_version, "-skip", "Kustomization",
           "-schema-location", "default"]
    for loc in schema_locations:
        cmd += ["-schema-location", loc]
    if ignore_missing:
        cmd.append("-ignore-missing-schemas")
    code, out, err = run(cmd + list(files))
    return Result("kubeconform", code == 0, (out + err).strip())


def kube_linter(files, config):
    code, out, err = run(["kube-linter", "lint", "--config", config] + list(files))
    return Result("kube-linter", code == 0, (out + err).strip())


def lint_checks_in(output):
    return set(re.findall(r"check:\s*([a-z0-9-]+)", output)) | set(re.findall(r'"Check":\s*"([a-z0-9-]+)"', output))


# --- reading the repository ----------------------------------------------------------------------

def parse_expect(path):
    """The ids on the first '# expect:' line of a fixture, or None if there is no such line."""
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            m = re.match(r"#\s*expect:\s*(.*)$", line)
            if m:
                ids = {t for t in re.split(r"[,\s]+", m.group(1).strip()) if t}
                return set() if ids == {"none"} else ids
            if line.strip() and not line.startswith("#"):
                break
    return None


def policy_rule_ids(root=ROOT):
    """Every rule id that a policy message can start with, read from the Rego sources."""
    ids = set()
    folder = os.path.join(root, "policy")
    for name in sorted(os.listdir(folder)):
        if name.endswith(".rego") and not name.endswith("_test.rego"):
            with open(os.path.join(folder, name), encoding="utf-8") as fh:
                ids |= set(re.findall(r'"\[([a-z0-9-]+)\]', fh.read()))
    return ids


def exemptable_rule_ids(root=ROOT):
    """The rule_ids set that exemptions.rego accepts in policy-gate/exempt."""
    with open(os.path.join(root, "policy", "exemptions.rego"), encoding="utf-8") as fh:
        text = fh.read()
    m = re.search(r"rule_ids\s*:=\s*\{(.*?)\}", text, re.S)
    return set(re.findall(r'"([a-z0-9-]+)"', m.group(1))) if m else set()


def kube_linter_checks(path):
    """The checks listed under 'include:' in a kube-linter config."""
    checks, inside, base = [], False, 0
    with open(path, encoding="utf-8") as fh:
        for raw in fh:
            line = raw.rstrip("\n")
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            indent = len(line) - len(line.lstrip())
            if not inside:
                if line.strip() == "include:":
                    inside, base = True, indent
                continue
            m = re.match(r"\s*-\s*[\"']?([a-z0-9-]+)[\"']?\s*(#.*)?$", line)
            if indent > base and m:
                checks.append(m.group(1))
            elif indent <= base:
                break
    return checks


def fixture_files(group, root=ROOT):
    return collect([os.path.join(root, "fixtures", group)]) if os.path.isdir(os.path.join(root, "fixtures", group)) else []


def coverage_problems(root=ROOT):
    """Checks that need no tools: every rule has a fixture, every fixture says what it expects."""
    problems = []
    groups = {"pass": "pass", "fail/policy": "policy", "fail/lint": "lint", "fail/schema": "schema"}
    expects = {}
    for group in groups:
        for f in fixture_files(group, root):
            e = parse_expect(f)
            rel = os.path.relpath(f, root)
            if e is None:
                problems.append("%s: no '# expect:' line" % rel)
                continue
            expects[(group, rel)] = e
            if group == "pass" and e:
                problems.append("%s: pass fixtures must say '# expect: none'" % rel)
            if group != "pass" and not e:
                problems.append("%s: a fail fixture must expect something" % rel)
            if group == "fail/schema" and e != {"schema"}:
                problems.append("%s: schema fixtures must say '# expect: schema'" % rel)
    if not any(g == "pass" for g, _ in expects):
        problems.append("fixtures/pass has no fixtures")
    policy_expected = set().union(*[e for (g, _), e in expects.items() if g == "fail/policy"]) if expects else set()
    lint_expected = set().union(*[e for (g, _), e in expects.items() if g == "fail/lint"]) if expects else set()
    for rid in sorted(policy_rule_ids(root) - policy_expected):
        problems.append("rule %s has no fixture in fixtures/fail/policy" % rid)
    for rid in sorted(policy_expected - policy_rule_ids(root)):
        problems.append("a fixture expects %s, which no policy defines" % rid)
    config = os.path.join(root, ".kube-linter.yaml")
    included = set(kube_linter_checks(config))
    for cid in sorted(included - lint_expected):
        problems.append("kube-linter check %s has no fixture in fixtures/fail/lint" % cid)
    for cid in sorted(lint_expected - included):
        problems.append("a lint fixture expects %s, which .kube-linter.yaml does not include" % cid)
    if not any(g == "fail/schema" for g, _ in expects):
        problems.append("fixtures/fail/schema has no fixtures")
    declared = exemptable_rule_ids(root)
    actual = policy_rule_ids(root) - set(META_RULES)
    if declared != actual:
        problems.append("exemptions.rego rule_ids %s does not match the rules in policy/: %s" % (sorted(declared), sorted(actual)))
    return problems


# --- commands ------------------------------------------------------------------------------------

def say(line=""):
    print(line)


def cmd_check(args):
    try:
        files = collect(args.paths, args.exclude)
    except FileNotFoundError as exc:
        say("error: no such file or directory: %s" % exc)
        return 2
    if not files:
        say("error: no manifest files (.yaml, .yml, .json) found under %s" % ", ".join(args.paths))
        return 2
    steps = []
    if "kubeconform" not in args.skip:
        steps.append(lambda: kubeconform(files, args.k8s_version, args.schema_location, args.ignore_missing_schemas))
    if "kube-linter" not in args.skip:
        steps.append(lambda: kube_linter(files, args.kube_linter_config))
    if "conftest" not in args.skip:
        steps.append(lambda: conftest(files, args.policy))
    failed = False
    try:
        for step in steps:
            r = step()
            say("%s %s (%d files)" % ("PASS" if r.ok else "FAIL", r.tool, len(files)))
            if not r.ok:
                failed = True
                for f, m in r.findings:
                    say("  %s: %s" % (f, m))
                if r.detail:
                    say("\n".join("  " + line for line in r.detail.splitlines()))
    except ToolMissing as exc:
        say("error: %s" % exc)
        return 2
    return 1 if failed else 0


def cmd_fixtures(args):
    problems = coverage_problems()
    if problems:
        for p in problems:
            say("FAIL %s" % p)
        return 1
    root = ROOT
    cfg = args.kube_linter_config
    pol = args.policy
    k8s = args.k8s_version
    try:
        for group in ("pass", "fail/policy", "fail/lint"):
            files = fixture_files(group, root)
            r = kubeconform(files, k8s)
            if not r.ok:
                problems.append("fixtures/%s must be valid Kubernetes objects:\n%s" % (group, r.detail))
        for f in fixture_files("pass", root):
            rel = os.path.relpath(f, root)
            c = conftest([f], pol)
            if not c.ok:
                problems.append("%s should pass the policies but: %s" % (rel, "; ".join(m for _, m in c.findings) or c.detail))
            k = kube_linter([f], cfg)
            if not k.ok:
                problems.append("%s should pass kube-linter but:\n%s" % (rel, k.detail))
        for f in fixture_files("fail/policy", root):
            rel = os.path.relpath(f, root)
            expected = parse_expect(f)
            c = conftest([f], pol)
            if c.detail:
                problems.append("%s: %s" % (rel, c.detail))
                continue
            got = {rule_id(m) for _, m in c.findings}
            if got != expected:
                problems.append("%s: expected rules %s but the policies reported %s" % (rel, sorted(expected), sorted(got)))
            k = kube_linter([f], cfg)
            if not k.ok:
                problems.append("%s should be clean for kube-linter (it only breaks policy):\n%s" % (rel, k.detail))
        for f in fixture_files("fail/lint", root):
            rel = os.path.relpath(f, root)
            expected = parse_expect(f)
            k = kube_linter([f], cfg)
            found = lint_checks_in(k.detail)
            if k.ok or not expected <= found:
                problems.append("%s: expected kube-linter checks %s, got %s (exit %s)\n%s"
                                % (rel, sorted(expected), sorted(found), "0" if k.ok else "non-zero", k.detail))
            c = conftest([f], pol)
            if not c.ok:
                problems.append("%s should be clean for the policies (it only breaks a lint check): %s"
                                % (rel, "; ".join(m for _, m in c.findings) or c.detail))
        for f in fixture_files("fail/schema", root):
            rel = os.path.relpath(f, root)
            if kubeconform([f], k8s).ok:
                problems.append("%s should fail schema validation but kubeconform accepted it" % rel)
    except ToolMissing as exc:
        say("error: %s" % exc)
        return 2
    total = sum(len(fixture_files(g, root)) for g in ("pass", "fail/policy", "fail/lint", "fail/schema"))
    if problems:
        for p in problems:
            say("FAIL %s" % p)
        say("\n%d problem(s) in %d fixtures" % (len(problems), total))
        return 1
    say("OK: %d fixtures behave as declared (%d rules, %d lint checks)"
        % (total, len(policy_rule_ids()), len(kube_linter_checks(cfg))))
    return 0


def cmd_rules(args):
    for rid in sorted(policy_rule_ids()):
        say(rid)
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog="gate.py", description="Kubernetes manifest gate: kubeconform, kube-linter, conftest.")
    sub = p.add_subparsers(dest="command", required=True)

    def common(s):
        s.add_argument("--policy", default=os.path.join(ROOT, "policy"), help="directory of Rego policies")
        s.add_argument("--kube-linter-config", default=os.path.join(ROOT, ".kube-linter.yaml"))
        s.add_argument("--k8s-version", default=DEFAULT_K8S_VERSION, help="Kubernetes version to validate against")

    c = sub.add_parser("check", help="check manifests")
    c.add_argument("paths", nargs="+", help="files or directories of rendered manifests")
    c.add_argument("--exclude", action="append", default=[], help="glob of files to leave out (repeatable)")
    c.add_argument("--skip", action="append", default=[], choices=["kubeconform", "kube-linter", "conftest"],
                   help="leave a tool out (repeatable)")
    c.add_argument("--schema-location", action="append", default=[], help="extra kubeconform schema location, for CRDs (repeatable)")
    c.add_argument("--ignore-missing-schemas", action="store_true", help="do not fail on kinds with no schema (CRDs)")
    common(c)
    c.set_defaults(func=cmd_check)

    f = sub.add_parser("fixtures", help="run the fixture suite")
    common(f)
    f.set_defaults(func=cmd_fixtures)

    r = sub.add_parser("rules", help="list rule ids")
    r.set_defaults(func=cmd_rules)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
