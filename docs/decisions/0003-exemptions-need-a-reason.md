# 3. Exemptions are annotations with a reason, and they fail closed

Status: accepted

## Context

Some workloads legitimately break a rule: a node agent needs the host network and `/proc`. A gate with no way to say so gets bypassed wholesale; a gate with a silent way to say so stops meaning anything.

## Decision

A workload exempts itself from named rules with the annotation `policy-gate/exempt`, and the exemption counts only if `policy-gate/reason` holds a non-blank sentence. An exemption without a reason is ignored and reported (`exemption-needs-reason`). A rule id that does not exist is an error (`unknown-exemption`), so a typo cannot quietly switch off nothing and look like it worked. An exemption covers only the rules it names.

## Consequences

- The reason is in the diff, reviewed with the change, and searchable with `grep policy-gate/reason`.
- Exemptions live on the object, so they travel with the workload and disappear with it.
- Anyone who can edit the manifest can add an exemption. This is a review aid, not an access control: pair it with code owners on the directories that matter, and enforce at admission for the rules that must never be bypassed.
- Exemptions apply only to the Rego rules. kube-linter and kubeconform findings are fixed, not exempted.
