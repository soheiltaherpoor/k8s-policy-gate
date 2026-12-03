package main

import rego.v1

# Each message starts with its rule id in brackets. Tooling (and the fixture suite)
# relies on that prefix.

deny contains msg if {
	some c in containers
	unpinned(c.image)
	not exempt("no-latest-tag")
	msg := sprintf("[no-latest-tag] %s: container %q uses image %q; pin a version tag or a digest", [workload, c.name, c.image])
}

deny contains msg if {
	some c in containers
	some resource in ["cpu", "memory"]
	not c.resources.limits[resource]
	not exempt("resource-limits")
	msg := sprintf("[resource-limits] %s: container %q has no %s limit", [workload, c.name, resource])
}

# Non-root can be set on the container or, if the container is silent, on the pod.
non_root(c) if object.get(security_context(c), "runAsNonRoot", "unset") == true

non_root(c) if {
	object.get(security_context(c), "runAsNonRoot", "unset") == "unset"
	object.get(object.get(pod_spec, "securityContext", {}), "runAsNonRoot", false) == true
}

deny contains msg if {
	some c in containers
	not non_root(c)
	not exempt("run-as-non-root")
	msg := sprintf("[run-as-non-root] %s: container %q must set runAsNonRoot: true (on the container, or on the pod if the container does not override it)", [workload, c.name])
}

deny contains msg if {
	some c in containers
	sc := security_context(c)
	sc.privileged == true
	not exempt("no-privileged")
	msg := sprintf("[no-privileged] %s: container %q runs privileged", [workload, c.name])
}

# Must be set to false explicitly; Kubernetes allows escalation when it is left out.
deny contains msg if {
	some c in containers
	object.get(security_context(c), "allowPrivilegeEscalation", true) != false
	not exempt("no-privilege-escalation")
	msg := sprintf("[no-privilege-escalation] %s: container %q must set allowPrivilegeEscalation: false", [workload, c.name])
}

deny contains msg if {
	some field in ["hostNetwork", "hostPID", "hostIPC"]
	pod_spec[field] == true
	not exempt("no-host-namespaces")
	msg := sprintf("[no-host-namespaces] %s: %s is true", [workload, field])
}

deny contains msg if {
	some v in pod_spec.volumes
	v.hostPath
	not exempt("no-hostpath")
	msg := sprintf("[no-hostpath] %s: volume %q mounts the host path %q", [workload, v.name, object.get(v.hostPath, "path", "?")])
}
