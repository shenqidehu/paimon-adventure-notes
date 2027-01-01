"""提示词模板的变量解析与测试沙盒 mock 渲染（不联网）。

约定
----
- 占位符语法：``{{name}}``，``name`` 为 ASCII 标识符 ``[A-Za-z_][A-Za-z0-9_]*``，允许花括号内空白。
- 保存前校验：未闭合/非法的 ``{{``/``}}``、空变量名、重复变量均拒绝（``TemplateSyntaxError``）。
- mock 渲染：只做样例替换与粗略 token 估算，不调用任何 AI provider。
- 防提示注入：:data:`DATA_VARIABLES` 中的变量（上下文、记忆、检索结果、用户输入等）渲染为
  ``<data name="...">...</data>`` 数据块；值中的 ``<``/``>`` 与 ``&`` 被转义，防止提前闭合数据块
  或伪造系统标签。数据块是数据，不拼进系统指令。
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Any

#: 占位符正则：``{{ name }}``。
_PLACEHOLDER_RE = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")

#: 作为数据块渲染的变量名（数据与系统指令分区；记忆/检索/用户输入不得当指令）。
DATA_VARIABLES: frozenset[str] = frozenset(
    {
        "context",
        "memory",
        "sources",
        "selection",
        "question",
        "student_answer",
        "history",
        "retrieved",
        "evidence",
        "output_schema",
        "user_input",
    }
)


class TemplateSyntaxError(ValueError):
    """提示词模板占位符语法非法（消息不含模板正文）。"""


def extract_template_variables(template: str) -> list[str]:
    """解析模板中的变量名（按首次出现顺序去重）；语法非法抛 ``TemplateSyntaxError``。

    规则::

        {{ name }}        合法，name 为 ASCII 标识符
        {{}} / {{ 1x }}   非法
        {{ name }}}       非法（尾部多余 ``}`` 会留下未配对的 ``}}``）
        {{ name           非法（未闭合）
    """
    if not isinstance(template, str):
        raise TemplateSyntaxError("Template must be a string")
    names: list[str] = []
    seen: set[str] = set()
    pos = 0
    for match in _PLACEHOLDER_RE.finditer(template):
        between = template[pos : match.start()]
        if "{{" in between or "}}" in between:
            raise TemplateSyntaxError("Invalid or unclosed placeholder in template")
        name = match.group(1)
        pos = match.end()
        if name not in seen:
            seen.add(name)
            names.append(name)
    tail = template[pos:]
    if "{{" in tail or "}}" in tail:
        raise TemplateSyntaxError("Invalid or unclosed placeholder in template")
    return names


def _escape_data_value(text: str) -> str:
    """转义数据块内容，避免伪造/提前关闭 ``<data>`` 标签或实体注入。"""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _format_variable(name: str, value: Any) -> str:
    """把样例值渲染为数据块（数据类变量）或纯文本（普通变量）。"""
    if isinstance(value, str):
        text = value
    else:
        text = json.dumps(value, ensure_ascii=False)
    if name in DATA_VARIABLES:
        return f'<data name="{name}">{_escape_data_value(text)}</data>'
    return text


def render_prompt_mock(
    template: str,
    template_variables: list[str],
    sample: Mapping[str, Any],
) -> dict[str, Any]:
    """用样例变量渲染模板并估算 token（mock，不联网、不调用 provider）。

    参数:
        template: 模板正文（已保存的草稿或发布版本）。
        template_variables: 模板声明的变量列表。
        sample: 样例变量映射；缺失的变量原样保留并在 ``unresolved_variables`` 中列出。

    返回:
        ``{"rendered", "estimated_tokens", "variables", "supplied_variables",
        "unresolved_variables", "extra_variables"}``。
    """
    rendered_parts: list[str] = []
    pos = 0
    unresolved: list[str] = []
    supplied: list[str] = []
    for match in _PLACEHOLDER_RE.finditer(template):
        rendered_parts.append(template[pos : match.start()])
        name = match.group(1)
        if name in sample:
            rendered_parts.append(_format_variable(name, sample[name]))
            if name not in supplied:
                supplied.append(name)
        else:
            rendered_parts.append(match.group(0))
            if name not in unresolved:
                unresolved.append(name)
        pos = match.end()
    rendered_parts.append(template[pos:])
    rendered = "".join(rendered_parts)
    declared = list(template_variables)
    extra = [str(key) for key in sample if key not in declared]
    return {
        "rendered": rendered,
        "estimated_tokens": (len(rendered) + 3) // 4,
        "variables": declared,
        "supplied_variables": supplied,
        "unresolved_variables": unresolved,
        "extra_variables": extra,
    }
