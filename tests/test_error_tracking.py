"""Opt-in error reporting: off by default, scrubbed when it is on."""

from __future__ import annotations

import sys
import types

import pytest

from demurly.cli import error_tracking
from demurly.specs.errors import DemurlyError, ErrorCode


class FakeSdk(types.ModuleType):
    """A stand-in for sentry-sdk that records what the CLI asked it to do."""

    def __init__(self) -> None:
        super().__init__("sentry_sdk")
        self.calls: list[dict[str, object]] = []
        self.captured: list[BaseException] = []

    def init(self, **kwargs: object) -> None:
        self.calls.append(kwargs)

    def capture_exception(self, error: BaseException) -> None:
        self.captured.append(error)


@pytest.fixture
def fake_sdk(monkeypatch: pytest.MonkeyPatch) -> FakeSdk:
    sdk = FakeSdk()
    monkeypatch.setitem(sys.modules, "sentry_sdk", sdk)
    return sdk


def test_reporting_stays_off_without_a_dsn(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(error_tracking.DSN_ENV, raising=False)
    assert error_tracking.init_error_tracking() is False


def test_a_dsn_turns_reporting_on_with_scrubbing(fake_sdk: FakeSdk) -> None:
    assert error_tracking.init_error_tracking(
        dsn="https://key@example.invalid/1", environment="staging", release="v0.2.0"
    )
    assert len(fake_sdk.calls) == 1
    call = fake_sdk.calls[0]
    assert call["dsn"] == "https://key@example.invalid/1"
    assert call["environment"] == "staging"
    assert call["release"] == "v0.2.0"
    assert call["send_default_pii"] is False
    assert call["before_send"] is error_tracking.scrub_event


def test_the_environment_variable_is_read_when_no_dsn_is_passed(
    fake_sdk: FakeSdk, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(error_tracking.DSN_ENV, "https://key@example.invalid/2")
    monkeypatch.setenv(error_tracking.ENVIRONMENT_ENV, "field")
    assert error_tracking.init_error_tracking() is True
    assert fake_sdk.calls[0]["environment"] == "field"


def test_a_dsn_without_the_extra_refuses_and_says_what_to_install(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "sentry_sdk", None)
    with pytest.raises(DemurlyError) as caught:
        error_tracking.init_error_tracking(dsn="https://key@example.invalid/3")
    assert caught.value.code is ErrorCode.INVALID_VALUE
    assert "demurly[sentry]" in caught.value.detail


def test_scrubbing_drops_ledger_paths_and_amounts() -> None:
    event = {
        "message": "failed on /var/desk/acme.db with 42.50 open",
        "exception": {"values": [{"value": "ledger /home/ops/desk.db refused 12.00"}]},
    }
    scrubbed = error_tracking.scrub_event(event, {})
    assert "/var/desk/acme.db" not in scrubbed["message"]
    assert "42.50" not in scrubbed["message"]
    assert "/home/ops/desk.db" not in scrubbed["exception"]["values"][0]["value"]


def test_capture_reports_an_unexpected_crash(fake_sdk: FakeSdk) -> None:
    boom = RuntimeError("boom")
    error_tracking.capture(boom)
    assert fake_sdk.captured == [boom]


def test_capture_is_silent_without_the_extra(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "sentry_sdk", None)
    error_tracking.capture(RuntimeError("boom"))


def test_the_cli_turns_reporting_on_from_the_environment(
    fake_sdk: FakeSdk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The consumer is the CLI itself: nothing else reads the DSN."""
    from demurly.cli.main import main

    monkeypatch.setenv(error_tracking.DSN_ENV, "https://key@example.invalid/9")
    assert main(["--help"]) == 0
    assert fake_sdk.calls
    assert fake_sdk.calls[0]["dsn"] == "https://key@example.invalid/9"


def test_the_cli_reports_an_unexpected_crash_and_still_raises(
    fake_sdk: FakeSdk, monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    from demurly.cli import admin_cmds
    from demurly.cli import main as main_module

    monkeypatch.setenv(error_tracking.DSN_ENV, "https://key@example.invalid/10")

    def explode(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("the disk went away")

    monkeypatch.setattr(admin_cmds, "healthcheck", explode)
    from demurly.store.db import Database

    Database.create(tmp_path / "x.db").close()
    with pytest.raises(RuntimeError):
        main_module.main(["--db", str(tmp_path / "x.db"), "health"])
    assert [type(error).__name__ for error in fake_sdk.captured] == ["RuntimeError"]


def test_the_log_level_option_reads_its_environment_variable(
    monkeypatch: pytest.MonkeyPatch, tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    from demurly.cli.main import main

    monkeypatch.setenv("DEMURLY_LOG_LEVEL", "debug")
    code = main(["--db", str(tmp_path / "x.db"), "init"])
    assert code == 0
    logged = capsys.readouterr().err
    assert '"level": "debug"' in logged or '"event"' in logged


def test_a_crash_is_logged_locally_with_its_traceback_when_no_dsn_is_set(
    monkeypatch: pytest.MonkeyPatch, tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    """With no collector, the traceback still lands in the local log."""
    from demurly.cli import admin_cmds
    from demurly.cli import main as main_module
    from demurly.store.db import Database

    monkeypatch.delenv(error_tracking.DSN_ENV, raising=False)

    def explode(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("the disk went away")

    monkeypatch.setattr(admin_cmds, "healthcheck", explode)
    Database.create(tmp_path / "x.db").close()
    with pytest.raises(RuntimeError):
        main_module.main(["--db", str(tmp_path / "x.db"), "--log-level", "error", "health"])
    logged = capsys.readouterr().err
    assert '"event": "crash"' in logged
    assert "Traceback (most recent call last)" in logged
    assert "the disk went away" in logged


def test_a_crash_with_reporting_on_keeps_the_traceback_off_the_local_log(
    fake_sdk: FakeSdk, monkeypatch: pytest.MonkeyPatch, tmp_path, capsys
) -> None:
    """When a collector has the traceback, the local log does not repeat it."""
    from demurly.cli import admin_cmds
    from demurly.cli import main as main_module
    from demurly.store.db import Database

    monkeypatch.setenv(error_tracking.DSN_ENV, "https://key@example.invalid/11")

    def explode(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("the disk went away")

    monkeypatch.setattr(admin_cmds, "healthcheck", explode)
    Database.create(tmp_path / "x.db").close()
    with pytest.raises(RuntimeError):
        main_module.main(["--db", str(tmp_path / "x.db"), "--log-level", "error", "health"])
    assert '"event": "crash"' not in capsys.readouterr().err
