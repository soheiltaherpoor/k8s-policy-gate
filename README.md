# k8s-policy-gate

[![CI](https://github.com/soheiltaherpoor/k8s-policy-gate/actions/workflows/ci.yml/badge.svg)](https://github.com/soheiltaherpoor/k8s-policy-gate/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A CI gate for Kubernetes manifests that stops `:latest` images, containers without limits, root containers, privileged pods and host mounts before they merge. kubeconform checks the schema, kube-linter checks how objects relate, and seven Rego rules (conftest) enforce the organisation's own rules. Every rule has a manifest that must fail and a manifest that must pass, and CI fails if one is missing.

## Why

"We have policies" usually means a wiki page and a Kyverno install that nobody tests. The failure modes are quiet: a rule that stopped matching after a refactor, an ignore added for one workload that now covers everything, a policy that passes because the fixture never exercised it. This gate treats the rules as code with tests: each rule is proven on a manifest that breaks it, the pass cases prove it does not cry wolf, and exemptions must carry a reason.

## How it fits together

```mermaid
flowchart LR
    pr([pull request]) --> render[render: kustomize or helm to files]
    render --> gate[tools/gate.py check]
    gate --> kc[kubeconform: schema, strict]
    gate --> kl[kube-linter: selectors, services, ports, env]
    gate --> ct[conftest: Rego rules]
    kc --> verdict{any failure?}
    kl --> verdict
    ct --> verdict
    verdict -->|yes| red([red check, message names the rule])
    verdict -->|no| green([green])
```

- **kubeconform** validates every object against the Kubernetes schema in strict mode, so a misspelt field fails as well as a wrong type.
- **kube-linter** runs only the [six structural checks](docs/rules.md) listed in `.kube-linter.yaml`, not its full default set.
- **conftest** runs the [rules in `policy/`](docs/rules.md): `no-latest-tag`, `resource-limits`, `run-as-non-root`, `no-privileged`, `no-privilege-escalation`, `no-host-namespaces`, `no-hostpath`.
- A workload can opt out of a rule with an annotation, but only with a written reason ([ADR 3](docs/decisions/0003-exemptions-need-a-reason.md)).

## Try it

Needs Linux x86_64 (on macOS use Homebrew for the three tools), Python 3.9 or newer and curl.

```sh
make install-tools   # pinned conftest, kubeconform and kube-linter into ~/.local/bin
make demo            # a good manifest passes; a hostPath mount is stopped, naming the rule
make fixtures        # every rule fires on its fail fixture and stays quiet on the pass fixtures
make check PATHS="deploy/ other.yaml"
```

What a stopped manifest looks like:

```text
FAIL conftest (1 files)
  fixtures/fail/policy/no-hostpath.yaml: [no-hostpath] Deployment/web: volume "docker" mounts the host path "/var/lib/docker"
```

Kustomize and Helm output must be rendered to files first, for example `kustomize build overlays/prod > /tmp/prod.yaml`, then checked. To use it in another repository, copy [`examples/consumer-workflow.yml`](examples/consumer-workflow.yml).

Pinned tool versions (CI runs exactly these): conftest 0.71.1, kubeconform 0.8.0, kube-linter 0.8.3.

## How it was tested

- `make test` runs the unit tests of the runner (`tools/gate.py`) against stand-in tools: argument handling, output parsing, exit codes, and every way the fixture suite can notice a misbehaving tool. It needs no external binaries.
- `make policy-test` runs the Rego unit tests with `conftest verify`: each rule on a manifest that breaks it, one that does not, every workload kind, init containers, and the exemption cases.
- `make fixtures` runs the 35 fixtures through the real conftest, kubeconform and kube-linter. A `# expect:` line at the top of each file says what it must trigger. Pass fixtures must be clean for all three tools; each fail fixture must break exactly the rule it declares and nothing else. The suite also fails if a rule or an enabled lint check has no fixture.

The Rego policies and the fixtures were written and reviewed without running the real tools locally, so CI is where they are proven; the runner and the coverage checks are also tested without the tools. The pinned versions are the ones CI runs.

## Limitations

- **Files, not clusters.** It checks what is in git. Objects applied by hand or created by an operator are not covered. Enforce the rules that must never be bypassed at admission too; [ADR 1](docs/decisions/0001-conftest-in-ci-not-admission.md) explains why this repository stops at CI.
- **Exemptions are a review aid, not access control.** Anyone who can edit a manifest can add one. Use code owners.
- **Custom resources** have no schema in kubeconform by default. Pass `--schema-location` for the CRDs you use, or `--ignore-missing-schemas`.
- **Kubernetes 1.31 schemas by default**; change it with `--k8s-version`.
- **Probe checks are left out** on purpose: whether a Job or a sidecar needs a probe depends on the workload. See [rules](docs/rules.md).
- **Not a replacement for Pod Security Admission**; several rules overlap with it so the failure shows up in the pull request.
- **Linux x86_64 installer only.** The tests and the runner are portable Python.

## Design decisions

1. [Policies in Rego, run by conftest in CI](docs/decisions/0001-conftest-in-ci-not-admission.md)
2. [Three tools, one job each, and a fixture that breaks only one thing](docs/decisions/0002-three-tools-one-job-each.md)
3. [Exemptions are annotations with a reason, and they fail closed](docs/decisions/0003-exemptions-need-a-reason.md)

## License

MIT. See [LICENSE](LICENSE).
