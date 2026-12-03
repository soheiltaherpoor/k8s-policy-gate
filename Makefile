PYTHON ?= python3
PATHS ?= fixtures/pass

.PHONY: help install-tools test policy-test fixtures check demo lint

help:
	@echo "install-tools  install pinned conftest, kubeconform and kube-linter (Linux x86_64)"
	@echo "test           unit tests for the runner; needs no external tools"
	@echo "policy-test    Rego unit tests (conftest verify)"
	@echo "fixtures       prove every rule fires on its fail fixture and stays quiet on the pass fixtures"
	@echo "check          run the gate: make check PATHS='deploy/ other.yaml'"
	@echo "demo           pass a good manifest, then watch a bad one get stopped"
	@echo "lint           flake8 on the Python"

install-tools:
	bash scripts/install-tools.sh

test:
	$(PYTHON) -m unittest discover -s tests -t . -v

policy-test:
	conftest verify --policy policy

fixtures:
	$(PYTHON) tools/gate.py fixtures

check:
	$(PYTHON) tools/gate.py check $(PATHS)

demo:
	$(PYTHON) tools/gate.py check fixtures/pass
	@echo
	@echo "Now a manifest that mounts a host path (expected to fail):"
	@if $(PYTHON) tools/gate.py check fixtures/fail/policy/no-hostpath.yaml; then echo "unexpected: the gate let it through"; exit 1; fi

lint:
	$(PYTHON) -m flake8 --max-line-length 140 tools tests
