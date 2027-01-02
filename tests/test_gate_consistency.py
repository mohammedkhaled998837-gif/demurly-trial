"""Every gate is declared in exactly one class, and both places agree.

A local gate runs offline on any machine, so it must stop both the batch and the
tag. A gate that needs the network or docker cannot run where the tag is cut, so
it stops the batch only and says so in CONTRIBUTING. This test holds the two
files to that, and refuses a `continue-on-error` that is not on the recorded
list.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CI = ROOT / ".github" / "workflows" / "ci.yml"
CONTRIBUTING = ROOT / "CONTRIBUTING.md"

# Local gate name in scripts/release.py -> the command marker CI must run too.
LOCAL_GATES = {
    "lint": "ruff check src tests scripts tools",
    "format": "ruff format --check src tests scripts tools",
    "types": "mypy src",
    "security": "ruff check --select S src",
    "tests": "--cov-fail-under=93",
}

# Gates that need the network or docker: they stop the batch and only the batch.
CI_ONLY_MARKERS = ("pip-audit", "docker build")

# The one gate allowed to be non-blocking, because the programme's ceiling for it
# is not this repository's to set.
RECORDED_EXCEPTIONS = {"Near-duplicate report"}


def _release_gates() -> dict[str, str]:
    spec = importlib.util.spec_from_file_location("release_script", ROOT / "scripts" / "release.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return {name: " ".join(command) for name, command in module.GATES}


def _ci_text() -> str:
    return CI.read_text(encoding="utf-8")


def _ci_steps() -> list[str]:
    text = _ci_text()
    return ["- name: " + block for block in text.split("\n      - name: ")[1:]]


def test_local_gates_are_in_both_places() -> None:
    gates = _release_gates()
    assert set(gates) == set(LOCAL_GATES), (
        "release.py gates changed; declare each one as local or CI-only here too"
    )
    ci = _ci_text()
    for name, marker in LOCAL_GATES.items():
        assert marker in gates[name], f"{name} gate does not run {marker!r}"
        assert marker in ci, f"CI does not run the local gate {name} ({marker!r})"


def test_ci_only_gates_stay_out_of_the_release_script() -> None:
    joined = " ".join(_release_gates().values())
    for marker in CI_ONLY_MARKERS:
        assert marker not in joined, f"{marker} needs an environment the tag is not cut in"
    ci = _ci_text()
    for marker in CI_ONLY_MARKERS:
        assert marker in ci, f"the CI-only gate {marker!r} left the workflow"


def test_ci_only_gates_are_documented() -> None:
    contributing = CONTRIBUTING.read_text(encoding="utf-8")
    assert "CI-only" in contributing, "CONTRIBUTING must name the class of gate it cannot run"
    for marker in ("pip-audit", "docker", "fresh_install"):
        assert marker in contributing, f"CONTRIBUTING does not mention the CI-only gate {marker}"


def test_continue_on_error_is_only_on_recorded_exceptions() -> None:
    for step in _ci_steps():
        if "continue-on-error: true" not in step:
            continue
        name = step.splitlines()[0].removeprefix("- name: ").strip()
        assert name in RECORDED_EXCEPTIONS, (
            f"step {name!r} is non-blocking without a recorded reason"
        )


def test_the_audit_covers_the_runtime_set_only() -> None:
    ci = _ci_text()
    script = ROOT / "scripts" / "audit_runtime.py"
    assert "scripts/audit_runtime.py" in ci, "CI must audit through the runtime-set script"
    assert "pip-audit -r requirements.lock" not in ci, (
        "a bare audit resolves into the development toolchain"
    )
    body = script.read_text(encoding="utf-8")
    assert "--no-deps" in body, "the audit must not resolve dependencies of its own"
    assert "requirements.lock" in body
    security = (ROOT / "SECURITY.md").read_text(encoding="utf-8")
    assert "runtime set" in security, "SECURITY.md must say what the audit covers"


def test_the_clean_install_gate_runs_in_ci_only() -> None:
    """A gate that needs the network cannot run where the tag is cut."""
    ci = _ci_text()
    assert "scripts/fresh_install.py" in ci, "CI must install from nothing"
    release = (ROOT / "scripts" / "release.py").read_text(encoding="utf-8")
    assert "fresh_install" not in release, "the tag does not build a virtual environment"
