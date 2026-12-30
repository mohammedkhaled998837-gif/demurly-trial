"""The gate record a tag may reuse, and the three ways it must refuse.

The release script runs the gates in one call and tags in another, because the
whole thing does not always fit in one command window. The record is what ties
the two: it names the commit and the gates, and it is refused when either moved.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _script():
    spec = importlib.util.spec_from_file_location("release_script", ROOT / "scripts" / "release.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(module, record: dict) -> None:
    module.GATE_RECORD.write_text(json.dumps(record), encoding="utf-8")


def test_a_fresh_record_for_this_commit_is_accepted(tmp_path) -> None:
    module = _script()
    module.GATE_RECORD = tmp_path / "record.json"
    module.write_gate_record()
    record = module.read_gate_record()
    assert record["head"] == module.head_of()
    assert record["gates"] == [{"name": name, "ok": True} for name, _ in module.GATES]


def test_a_record_from_another_commit_is_refused(tmp_path) -> None:
    module = _script()
    module.GATE_RECORD = tmp_path / "record.json"
    module.write_gate_record()
    record = json.loads(module.GATE_RECORD.read_text(encoding="utf-8"))
    record["head"] = "0" * 40
    _write(module, record)
    with pytest.raises(module.Refused, match="another commit"):
        module.read_gate_record()


def test_a_record_with_a_shorter_gate_list_is_refused(tmp_path) -> None:
    module = _script()
    module.GATE_RECORD = tmp_path / "record.json"
    module.write_gate_record()
    record = json.loads(module.GATE_RECORD.read_text(encoding="utf-8"))
    record["gates"] = record["gates"][:-1]
    record["digest"] = module._record_digest(record["head"], record["gates"])
    _write(module, record)
    with pytest.raises(module.Refused, match="gate list changed"):
        module.read_gate_record()


def test_a_missing_record_is_refused(tmp_path) -> None:
    module = _script()
    module.GATE_RECORD = tmp_path / "nothing.json"
    with pytest.raises(module.Refused, match="no gate record"):
        module.read_gate_record()


def test_a_tampered_digest_is_refused(tmp_path) -> None:
    module = _script()
    module.GATE_RECORD = tmp_path / "record.json"
    module.write_gate_record()
    record = json.loads(module.GATE_RECORD.read_text(encoding="utf-8"))
    record["digest"] = "deadbeef"
    _write(module, record)
    with pytest.raises(module.Refused, match="digest"):
        module.read_gate_record()
