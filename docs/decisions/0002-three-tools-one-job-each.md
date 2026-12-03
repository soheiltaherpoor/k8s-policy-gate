# 2. Three tools, one job each, and a fixture that breaks only one thing

Status: accepted

## Context

A single tool that claims to validate Kubernetes manifests usually does one thing well and the rest poorly. Schema validation, relationships between objects and organisational policy are different problems. A gate that mixes them gets noisy, people add ignores, and the ignores outlive the reason.

## Decision

kubeconform checks that objects are valid against the Kubernetes schema (strict, so misspelt fields fail). kube-linter checks how objects relate to each other (selectors, Services with no pods, probe ports). conftest checks the organisation's own rules. The built-in kube-linter defaults are switched off, so its checks are exactly the list in `.kube-linter.yaml`.

Every rule and every enabled lint check has a fixture, and every fixture breaks exactly one thing and passes the other tools. A `# expect:` line at the top of each file says what it should trigger. `tools/gate.py fixtures` fails if a rule has no fixture, if a fixture reports something other than it declares, or if a pass fixture is flagged by anything.

## Consequences

- Adding a rule without a fixture, or a fixture that proves nothing, fails CI.
- A tool upgrade that changes behaviour shows up as a specific fixture failing, not as a vague change in output. Versions are pinned in `scripts/install-tools.sh`.
- Pinned tool versions go stale; bumping them is a deliberate change that the fixture suite checks.
- Leaving probe-presence checks out keeps the gate quiet on Jobs and sidecars. Teams that want them add the check and a fixture.
