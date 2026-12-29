"""Top-level command-line options."""
from __future__ import annotations

import pytest

from remotecontrol import __version__
from remotecontrol.__main__ import build_parser


def test_version_option_exits_without_a_subcommand(capsys):
    with pytest.raises(SystemExit) as exc:
        build_parser().parse_args(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.strip() == f"remotecontrol {__version__}"
