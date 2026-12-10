import os

import pytest
from pcbai_core.kicad.ipc import detect_ipc_adapter

pytestmark = pytest.mark.skipif(os.name == "nt", reason="shell-script kicad-cli stubs require POSIX")


def test_ipc_detection_recognizes_api_server_subcommand(tmp_path):
    cli = tmp_path / "kicad-cli"
    cli.write_text('#!/bin/sh\necho "Subcommands: api-server pcb sch"\n', encoding="utf-8")
    cli.chmod(0o755)
    result = detect_ipc_adapter(cli)
    assert result["api_server"] is True
    assert result["api_server_message"] is None
    assert result["python_binding_module"] == "kipy"
    assert result["used_by_pcbai"] is False


def test_ipc_detection_reports_missing_api_server(tmp_path):
    cli = tmp_path / "kicad-cli"
    cli.write_text('#!/bin/sh\necho "Subcommands: pcb sch"\n', encoding="utf-8")
    cli.chmod(0o755)
    result = detect_ipc_adapter(cli)
    assert result["available"] is False
    assert result["api_server"] is False
    assert "api-server" in result["api_server_message"]
