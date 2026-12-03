package main

import rego.v1

safe_context := {"runAsNonRoot": true, "allowPrivilegeEscalation": false}

full_limits := {"cpu": "500m", "memory": "256Mi"}

container(image, limits, sc) := {
	"name": "app",
	"image": image,
	"resources": {"limits": limits},
	"securityContext": sc,
}

good_container := container("registry.example.com/team/app:1.4.2", full_limits, safe_context)

deployment_with(spec) := {
	"apiVersion": "apps/v1",
	"kind": "Deployment",
	"metadata": {"name": "web"},
	"spec": {"template": {"spec": spec}},
}

with_annotations(doc, notes) := object.union(doc, {"metadata": {"annotations": notes}})

# The set of rule ids a document violates.
hits(doc) := {id |
	msgs := deny with input as doc
	some msg in msgs
	id := substring(msg, 1, indexof(msg, "]") - 1)
}

test_good_deployment_is_clean if {
	hits(deployment_with({"containers": [good_container]})) == set()
}

test_objects_without_pods_are_ignored if {
	hits({"apiVersion": "v1", "kind": "Service", "metadata": {"name": "web"}, "spec": {"ports": [{"port": 80}]}}) == set()
}

test_latest_tag_is_denied if {
	hits(deployment_with({"containers": [container("nginx:latest", full_limits, safe_context)]})) == {"no-latest-tag"}
}

test_missing_tag_is_denied if {
	hits(deployment_with({"containers": [container("nginx", full_limits, safe_context)]})) == {"no-latest-tag"}
}

test_registry_port_is_not_a_tag if {
	hits(deployment_with({"containers": [container("localhost:5000/app", full_limits, safe_context)]})) == {"no-latest-tag"}
	hits(deployment_with({"containers": [container("localhost:5000/app:2.0", full_limits, safe_context)]})) == set()
}

test_digest_is_pinned if {
	hits(deployment_with({"containers": [container("nginx@sha256:0123456789abcdef", full_limits, safe_context)]})) == set()
}

test_missing_limit_is_denied if {
	hits(deployment_with({"containers": [container("app:1.0", {"cpu": "1"}, safe_context)]})) == {"resource-limits"}
	hits(deployment_with({"containers": [container("app:1.0", {}, safe_context)]})) == {"resource-limits"}
}

test_container_without_resources_is_denied if {
	c := {"name": "app", "image": "app:1.0", "securityContext": safe_context}
	hits(deployment_with({"containers": [c]})) == {"resource-limits"}
}

test_root_is_denied_when_nothing_says_otherwise if {
	hits(deployment_with({"containers": [container("app:1.0", full_limits, {"allowPrivilegeEscalation": false})]})) == {"run-as-non-root"}
	hits(deployment_with({"containers": [container("app:1.0", full_limits, {"runAsNonRoot": false, "allowPrivilegeEscalation": false})]})) == {"run-as-non-root"}
}

test_pod_level_non_root_covers_a_silent_container if {
	spec := {
		"securityContext": {"runAsNonRoot": true},
		"containers": [container("app:1.0", full_limits, {"allowPrivilegeEscalation": false})],
	}
	hits(deployment_with(spec)) == set()
}

test_container_can_override_pod_level_non_root if {
	spec := {
		"securityContext": {"runAsNonRoot": true},
		"containers": [container("app:1.0", full_limits, {"runAsNonRoot": false, "allowPrivilegeEscalation": false})],
	}
	hits(deployment_with(spec)) == {"run-as-non-root"}
}

test_privileged_is_denied if {
	sc := {"runAsNonRoot": true, "allowPrivilegeEscalation": false, "privileged": true}
	hits(deployment_with({"containers": [container("app:1.0", full_limits, sc)]})) == {"no-privileged"}
}

test_privilege_escalation_must_be_explicitly_false if {
	hits(deployment_with({"containers": [container("app:1.0", full_limits, {"runAsNonRoot": true})]})) == {"no-privilege-escalation"}
	hits(deployment_with({"containers": [container("app:1.0", full_limits, {"runAsNonRoot": true, "allowPrivilegeEscalation": true})]})) == {"no-privilege-escalation"}
}

test_host_namespaces_are_denied if {
	hits(deployment_with({"hostNetwork": true, "containers": [good_container]})) == {"no-host-namespaces"}
	hits(deployment_with({"hostPID": true, "containers": [good_container]})) == {"no-host-namespaces"}
	hits(deployment_with({"hostIPC": true, "containers": [good_container]})) == {"no-host-namespaces"}
	hits(deployment_with({"hostNetwork": false, "containers": [good_container]})) == set()
}

test_hostpath_is_denied_but_other_volumes_are_fine if {
	bad := {"containers": [good_container], "volumes": [{"name": "proc", "hostPath": {"path": "/proc"}}]}
	fine := {"containers": [good_container], "volumes": [{"name": "scratch", "emptyDir": {}}]}
	hits(deployment_with(bad)) == {"no-hostpath"}
	hits(deployment_with(fine)) == set()
}

test_init_containers_are_checked if {
	spec := {"initContainers": [container("busybox:latest", full_limits, safe_context)], "containers": [good_container]}
	hits(deployment_with(spec)) == {"no-latest-tag"}
}

test_every_workload_kind_is_checked if {
	bad := {"containers": [container("app:latest", full_limits, safe_context)]}
	pod := {"apiVersion": "v1", "kind": "Pod", "metadata": {"name": "p"}, "spec": bad}
	cron := {"apiVersion": "batch/v1", "kind": "CronJob", "metadata": {"name": "c"}, "spec": {"jobTemplate": {"spec": {"template": {"spec": bad}}}}}
	hits(pod) == {"no-latest-tag"}
	hits(cron) == {"no-latest-tag"}
	every kind in ["Deployment", "StatefulSet", "DaemonSet", "ReplicaSet", "Job"] {
		hits({"kind": kind, "metadata": {"name": "w"}, "spec": {"template": {"spec": bad}}}) == {"no-latest-tag"}
	}
}

test_each_offending_container_is_reported if {
	spec := {"containers": [container("a:latest", full_limits, safe_context), container("b:latest", full_limits, safe_context)]}
	msgs := deny with input as deployment_with(spec)
	count(msgs) == 2
}

test_exemption_with_a_reason_switches_the_rule_off if {
	spec := {"hostNetwork": true, "containers": [good_container]}
	notes := {"policy-gate/exempt": "no-host-namespaces", "policy-gate/reason": "needs the node network"}
	hits(with_annotations(deployment_with(spec), notes)) == set()
}

test_exemption_only_covers_the_rules_it_names if {
	spec := {"hostNetwork": true, "containers": [container("app:latest", full_limits, safe_context)]}
	notes := {"policy-gate/exempt": "no-host-namespaces", "policy-gate/reason": "needs the node network"}
	hits(with_annotations(deployment_with(spec), notes)) == {"no-latest-tag"}
}

test_exemption_without_a_reason_is_ignored_and_reported if {
	spec := {"hostNetwork": true, "containers": [good_container]}
	notes := {"policy-gate/exempt": "no-host-namespaces"}
	hits(with_annotations(deployment_with(spec), notes)) == {"no-host-namespaces", "exemption-needs-reason"}
	blank := {"policy-gate/exempt": "no-host-namespaces", "policy-gate/reason": "  "}
	hits(with_annotations(deployment_with(spec), blank)) == {"no-host-namespaces", "exemption-needs-reason"}
}

test_unknown_exemption_is_an_error if {
	notes := {"policy-gate/exempt": "no-hostpth", "policy-gate/reason": "typo"}
	hits(with_annotations(deployment_with({"containers": [good_container]}), notes)) == {"unknown-exemption"}
}

test_several_exemptions_in_one_annotation if {
	spec := {"hostNetwork": true, "containers": [container("app:latest", full_limits, safe_context)]}
	notes := {"policy-gate/exempt": "no-host-namespaces, no-latest-tag", "policy-gate/reason": "legacy agent"}
	hits(with_annotations(deployment_with(spec), notes)) == set()
}
