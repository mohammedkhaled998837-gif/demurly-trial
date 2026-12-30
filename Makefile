.PHONY: check release

check:
	ruff check src tests scripts tools
	ruff format --check src tests scripts tools
	mypy src
	ruff check --select S src
	pytest -q --cov=demurly --cov-branch --cov-fail-under=93

release:
	@python scripts/release.py $(VERSION)
