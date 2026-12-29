"""Host tray state mapping (#57) and host pause."""
from __future__ import annotations

from remotecontrol import __version__
from remotecontrol.host import Host, HostConfig
from remotecontrol.injector import RecordingInjector
from remotecontrol.tray import (
    ICON_CONNECTED,
    ICON_PAUSED,
    ICON_RUNNING,
    ICON_STOPPED,
    host_clients,
    host_state,
    host_state_of,
    icon_for_state,
    tooltip_for_state,
)


def test_state_names():
    assert host_state(False, False, 0) == "stopped"
    assert host_state(True, False, 0) == "running"
    assert host_state(True, False, 1) == "connected"
    assert host_state(True, True, 1) == "paused"


def test_state_to_icon_mapping():
    assert icon_for_state("stopped") == ICON_STOPPED
    assert icon_for_state("running") == ICON_RUNNING
    assert icon_for_state("connected") == ICON_CONNECTED
    assert icon_for_state("paused") == ICON_PAUSED
    assert icon_for_state("unknown") == ICON_RUNNING


def test_tooltips_include_version_and_state():
    prefix = f"RemoteControl {__version__}: "
    assert tooltip_for_state("running") == prefix + "running"
    assert tooltip_for_state("stopped") == prefix + "stopped"
    assert tooltip_for_state("paused") == prefix + "paused"
    assert tooltip_for_state("connected", 1) == prefix + "connected (1 client)"
    assert tooltip_for_state("connected", 2) == prefix + "connected (2 clients)"


def test_host_state_from_host_object():
    cfg = HostConfig(
        port=0,
        width=320,
        height=180,
        fps=30,
        bitrate=1_000_000,
        capture="synthetic",
        injector="recording",
        verbose=False,
    )
    h = Host(cfg)
    h.injector = RecordingInjector()
    try:
        assert host_clients(h) == 0
        assert host_state_of(h) == "running"
        assert h.set_paused(True) is True
        assert h.set_paused(True) is False
        assert h.paused is True
        assert host_state_of(h) == "paused"
        assert h.stats_snapshot()["paused"] is True
        h.set_paused(False)
        assert host_state_of(h) == "running"
        assert h.stats_snapshot()["paused"] is False
    finally:
        h.stop()
