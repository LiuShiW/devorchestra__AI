"""提示词模板渲染的单元测试。"""

from app.agents.prompt import render


def test_render_replaces_nested_variables():
    """带点号路径的变量能正确取值。"""
    text, missing = render("需求：{{project.requirement}}", {"project": {"requirement": "登录页"}})
    assert text == "需求：登录页"
    assert missing == []


def test_render_keeps_unknown_variable():
    """未知变量保持原样并出现在缺失列表中，而不是变成空字符串。"""
    text, missing = render("你好 {{name}} {{a.b}} {{name}}", {})
    assert text == "你好 {{name}} {{a.b}} {{name}}"
    assert missing == ["a.b", "name"]


def test_render_accepts_spaces_and_plain_values():
    """变量两侧的空格会被忽略，普通字符串直接替换。"""
    text, _ = render("x={{ v }}", {"v": 3})
    assert text == "x=3"
