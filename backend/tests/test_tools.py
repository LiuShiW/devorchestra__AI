"""文件工具的单元测试：越界拒绝和输出截断。"""

import sys
from pathlib import Path

from app.agents.tools import bind_tools, safe_join, truncate


def test_truncate_keeps_head_and_tail():
    """超长输出保留头尾并带截断标记。"""
    text = "a" * 9000 + "END"
    result = truncate(text)
    assert "输出已截断" in result
    assert result.startswith("a" * 100)
    assert result.endswith("END")
    assert len(result) < len(text)
    assert truncate("short") == "short"


def test_safe_join_rejects_escape(tmp_path: Path):
    """解析后落在工作区之外的路径被拒绝。"""
    assert safe_join(tmp_path, "src/a.py") is not None
    assert safe_join(tmp_path, "../outside.txt") is None
    # 盘符路径只在 Windows 上是绝对路径。
    if sys.platform == "win32":
        assert safe_join(tmp_path, "C:/Windows/system32") is None
    else:
        assert safe_join(tmp_path, "/etc/passwd") is None


def test_tools_operate_inside_workspace(tmp_path: Path):
    """写入、列出、读取都在工作区内完成。"""
    tools = {t.name: t for t in bind_tools(["list_files", "read_file", "write_file"], tmp_path)}
    assert tools["write_file"].invoke({"path": "src/a.txt", "content": "hello"})
    assert tools["list_files"].invoke({"path": "."}) == "src/"
    assert tools["list_files"].invoke({"path": "src"}) == "src/a.txt"
    assert tools["read_file"].invoke({"path": "src/a.txt"}) == "hello"


def test_read_rejects_outside_path(tmp_path: Path):
    """读取工作区外的路径返回拒绝提示而不是抛异常。"""
    read_file = bind_tools(["read_file"], tmp_path)[0]
    assert read_file.invoke({"path": "../secret.txt"}).startswith("[拒绝]")
