# Security policy

This repository is a CI gate for Kubernetes manifests. It reads files; it does not talk to a cluster and holds no credentials.

If you find a way for a manifest that breaks a rule to pass the gate (a policy bypass), or a problem in `scripts/install-tools.sh`, please report it privately through GitHub's "Report a vulnerability" button on the Security tab rather than in a public issue. A manifest that gets through is the most useful report.

Things to know before relying on it:

- It checks files in git, not what is running. Objects applied by hand or created by an operator are not covered. Enforce the rules that must never be bypassed at admission as well.
- Anyone who can edit a manifest can add a `policy-gate/exempt` annotation. Put code owners on the directories that matter.
- The install script downloads release archives and verifies their checksums against the release's own checksum file (conftest, kubeconform) or a digest pinned in the script (kube-linter). Review a version bump like any other dependency change.
