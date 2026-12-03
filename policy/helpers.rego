package main

import rego.v1

# Kinds whose pod template sits at spec.template.spec.
workload_kinds := {"Deployment", "StatefulSet", "DaemonSet", "ReplicaSet", "Job"}

# The pod spec of whatever object is being checked. Undefined for anything that
# does not run pods (Service, ConfigMap, ...), which is how those are skipped.
pod_spec := input.spec if input.kind == "Pod"

pod_spec := input.spec.template.spec if input.kind in workload_kinds

pod_spec := input.spec.jobTemplate.spec.template.spec if input.kind == "CronJob"

# Containers and init containers alike.
containers contains c if some c in pod_spec.containers

containers contains c if some c in pod_spec.initContainers

workload := sprintf("%s/%s", [input.kind, object.get(input.metadata, "name", "unnamed")])

security_context(c) := object.get(c, "securityContext", {})

# Image references. An image is pinned when it has a digest or a tag other than "latest".
last_segment(image) := last if {
	segments := split(image, "/")
	last := segments[count(segments) - 1]
}

image_tag(image) := tag if {
	not contains(image, "@")
	parts := split(last_segment(image), ":")
	count(parts) == 2
	tag := parts[1]
	tag != ""
}

has_digest(image) if contains(image, "@sha256:")

unpinned(image) if {
	not has_digest(image)
	not image_tag(image)
}

unpinned(image) if {
	not has_digest(image)
	image_tag(image) == "latest"
}
