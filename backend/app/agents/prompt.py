"""提示词模板渲染。

模板语法为 ``{{ 变量名 }}``，变量名可带点号路径（如 ``project.requirement``）。
未知变量保持原样并记录下来，方便用户在预览时发现拼写错误，而不是悄悄变成空字符串。
"""

import re

_VAR_PATTERN = re.compile(r"\{\{\s*([A-Za-z_][\w]*(?:\.[\w]+)*)\s*\}\}")


def _lookup(variables: dict, path: str) -> object:
    """按点号路径在嵌套字典中取值，取不到返回 None。"""
    current: object = variables
    for part in path.split("."):
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current


def render(template: str, variables: dict) -> tuple[str, list[str]]:
    """渲染模板，返回 (渲染结果, 缺失的变量名列表)。"""
    missing: list[str] = []

    def replace(match: re.Match) -> str:
        path = match.group(1)
        value = _lookup(variables, path)
        if value is None:
            missing.append(path)
            return match.group(0)
        return str(value)

    return _VAR_PATTERN.sub(replace, template), sorted(set(missing))
