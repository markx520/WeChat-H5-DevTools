# -*- coding: utf-8 -*-
"""
tests/test_opensource_cli.py
开源版免注册全功能与基础命令契约自测
"""
import json
import sys
from pathlib import Path
from click.testing import CliRunner

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from wechat_h5_devtools.cli import cli


def test_opensource_commands_registered():
    expected = {
        "doctor", "status", "hook", "browser", "cdp", "proxy", "override",
        "open", "dump", "deobfuscate", "restore", "scan", "targets", "gui",
        "article-devtools", "article"
    }
    actual = set(cli.commands.keys())
    assert expected.issubset(actual), f"缺失开源基础命令: {expected - actual}"
    for forbidden in ("login", "register", "auth", "mcp", "eval"):
        assert forbidden not in actual, f"开源版不应包含会员专享命令: {forbidden}"


def test_doctor_and_status_no_auth_required():
    runner = CliRunner()
    res_doc = runner.invoke(cli, ["doctor", "--json"])
    assert res_doc.exit_code == 0, res_doc.output
    data_doc = json.loads(res_doc.output)
    assert "wechat" in data_doc and "python" in data_doc

    res_st = runner.invoke(cli, ["status", "--json"])
    assert res_st.exit_code == 0, res_st.output
    data_st = json.loads(res_st.output)
    assert "is_running" in data_st


if __name__ == "__main__":
    test_opensource_commands_registered()
    test_doctor_and_status_no_auth_required()
    print("[PASS] 开源版 CLI 免注册契约与环境诊断测试全部通过！")
