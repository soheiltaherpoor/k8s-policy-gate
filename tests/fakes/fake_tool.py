"""Stand-ins for conftest, kubeconform and kube-linter, driven by the fixtures' '# expect:' lines.

They let the unit tests exercise tools/gate.py (argument handling, parsing, expectations) without the
real binaries. They know nothing about Rego or schemas; the real tools are exercised in CI.
Set FAKE_MODE to make a tool misbehave on purpose.
"""
import json
import os
import re
import sys

MODE = os.environ.get("FAKE_MODE", "")


def expect(path):
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            m = re.match(r"#\s*expect:\s*(.*)$", line)
            if m:
                ids = [t for t in re.split(r"[,\s]+", m.group(1).strip()) if t]
                return [] if ids == ["none"] else ids
    return []


def group(path):
    p = path.replace(os.sep, "/")
    for g in ("fail/policy", "fail/lint", "fail/schema", "pass"):
        if "/%s/" % g in p or p.startswith("%s/" % g) or p.startswith("fixtures/%s/" % g):
            return g
    return ""


def conftest(argv):
    files, i = [], 0
    while i < len(argv):
        a = argv[i]
        if a in ("--policy", "--output"):
            i += 2
            continue
        if a in ("test", "--no-color"):
            i += 1
            continue
        files.append(a)
        i += 1
    if MODE == "conftest-garbage":
        print("boom")
        return 2
    out, failed = [], False
    for f in files:
        ids = expect(f) if group(f) == "fail/policy" else []
        if MODE == "conftest-extra":
            ids = ids + ["no-hostpath"]
        if MODE == "conftest-flags-pass" and group(f) == "pass":
            ids = ["no-latest-tag"]
        failures = [{"msg": "[%s] Deployment/web: fake finding" % i} for i in ids]
        failed = failed or bool(failures)
        out.append({"filename": f, "namespace": "main", "successes": 3, "failures": failures or None})
    print(json.dumps(out))
    return 1 if failed else 0


def kubeconform(argv):
    value_flags = {"-kubernetes-version", "-skip", "-schema-location"}
    files, i = [], 0
    while i < len(argv):
        if argv[i] in value_flags:
            i += 2
        elif argv[i].startswith("-"):
            i += 1
        else:
            files.append(argv[i])
            i += 1
    bad = [f for f in files if group(f) == "fail/schema" and MODE != "schema-accepts"]
    if MODE == "pass-invalid":
        bad += [f for f in files if group(f) == "pass"]
    for f in bad:
        print("%s - Deployment web failed validation: fake" % f)
    print("Summary: %d resources found in %d files - Invalid: %d" % (len(files), len(files), len(bad)))
    return 1 if bad else 0


def kube_linter(argv):
    files = [a for a in argv[3:]] if argv[:1] == ["lint"] else []
    code = 0
    for f in files:
        ids = []
        if group(f) == "fail/lint" and MODE != "lint-quiet":
            ids = expect(f)
        if group(f) == "pass" and MODE == "lint-flags-pass":
            ids = ["dangling-service"]
        if group(f) == "fail/policy" and MODE == "lint-flags-policy":
            ids = ["no-read-only-root-fs"]
        for i in ids:
            print("%s: (object: <no namespace>/web apps/v1, Kind=Deployment) fake (check: %s, remediation: fix it)" % (f, i))
        code = 1 if ids else code
    return code


if __name__ == "__main__":
    tool = sys.argv[1]
    sys.exit({"conftest": conftest, "kubeconform": kubeconform, "kube-linter": kube_linter}[tool](sys.argv[2:]))
