# Rules

Every rule runs on Pod, Deployment, StatefulSet, DaemonSet, ReplicaSet, Job and CronJob objects, and on init containers as well as containers. Anything else (Service, ConfigMap, Ingress, ...) is ignored by the policies. Each rule has a fixture in `fixtures/fail/policy` that breaks only that rule.

## Policies (conftest, `policy/`)

| Rule id | Stops | Fix |
| --- | --- | --- |
| `no-latest-tag` | An image with no tag, or the `latest` tag. A digest (`@sha256:...`) counts as pinned. | Pin a version tag or a digest. |
| `resource-limits` | A container without both a CPU and a memory limit. | Set `resources.limits.cpu` and `resources.limits.memory`. |
| `run-as-non-root` | A container that is not marked `runAsNonRoot: true` on the container, or on the pod when the container does not say otherwise. | Set `runAsNonRoot: true`. |
| `no-privileged` | `privileged: true`. | Remove it; grant the specific capability instead. |
| `no-privilege-escalation` | `allowPrivilegeEscalation` missing or `true`. Kubernetes allows escalation when the field is left out, so it must be set to `false`. | Set `allowPrivilegeEscalation: false`. |
| `no-host-namespaces` | `hostNetwork`, `hostPID` or `hostIPC` set to `true`. | Remove it, or exempt the workload with a reason. |
| `no-hostpath` | A `hostPath` volume. | Use `emptyDir`, a PersistentVolumeClaim or a ConfigMap, or exempt the workload with a reason. |
| `exemption-needs-reason` | `policy-gate/exempt` without a non-blank `policy-gate/reason`. The exemption is ignored. | Say why. |
| `unknown-exemption` | `policy-gate/exempt` naming something that is not a rule above, usually a typo. | Fix the id. |

## Structural checks (kube-linter, `.kube-linter.yaml`)

Built-in defaults are switched off; only these run.

| Check | Stops |
| --- | --- |
| `dangling-service` | A Service whose selector matches no workload in the files checked. |
| `mismatching-selector` | A workload whose selector does not match its own pod template labels. |
| `no-read-only-root-fs` | A container with a writable root filesystem. |
| `duplicate-env-var` | The same environment variable set twice in one container. |
| `env-var-secret` | A variable whose name contains `secret` (such as `API_SECRET`) set to a literal value instead of `secretKeyRef`. Matches on the name only; `DB_PASSWORD` is not caught. |
| `readiness-port` | A readiness probe that names a port the container does not declare. |

Probe-presence checks are deliberately left out: whether a Job or a sidecar needs a probe depends on the workload, and a gate that cries wolf gets switched off.

## Schema (kubeconform)

Every object is validated against the Kubernetes JSON schema for the chosen version (`--k8s-version`, default 1.31.0) in strict mode, so a misspelt field fails as well as a wrong type. Kinds without a schema (custom resources) fail unless you pass `--schema-location` for them or `--ignore-missing-schemas`.

## Exemptions

```yaml
metadata:
  annotations:
    policy-gate/exempt: "no-host-namespaces,no-hostpath"
    policy-gate/reason: "node-exporter reads the host's /proc and /sys"
```

The annotations go on the workload object itself. They exempt only the rules named, only for that object, and the reason ends up in git history next to the change. They do not apply to kube-linter or kubeconform.
