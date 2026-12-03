package main

import rego.v1

# A workload can opt out of a rule with two annotations on the object itself:
#
#   policy-gate/exempt: "no-hostpath,no-host-namespaces"
#   policy-gate/reason: "node-exporter must read the host's /proc and /sys"
#
# An exemption without a reason does not count, and an unknown rule id is an error,
# so a typo cannot silently switch a rule off.

# Every rule that can be exempted. A test keeps this in step with the rules below.
rule_ids := {
	"no-latest-tag",
	"resource-limits",
	"run-as-non-root",
	"no-privileged",
	"no-privilege-escalation",
	"no-host-namespaces",
	"no-hostpath",
}

annotations := object.get(input.metadata, "annotations", {})

exempt_ids := {id |
	some part in split(object.get(annotations, "policy-gate/exempt", ""), ",")
	id := trim_space(part)
	id != ""
}

has_reason if trim_space(object.get(annotations, "policy-gate/reason", "")) != ""

exempt(rule) if {
	has_reason
	rule in exempt_ids
}

deny contains msg if {
	count(exempt_ids) > 0
	not has_reason
	msg := sprintf("[exemption-needs-reason] %s: policy-gate/exempt is set without a policy-gate/reason, so the exemption is ignored", [workload])
}

deny contains msg if {
	some id in exempt_ids
	not id in rule_ids
	msg := sprintf("[unknown-exemption] %s: policy-gate/exempt names %q, which is not a rule", [workload, id])
}
