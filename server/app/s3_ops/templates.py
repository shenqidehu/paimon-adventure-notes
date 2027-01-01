"""打印模板基础：启程手册 / A4 练习单、热敏位图与可选 Chromium PDF 导出。

模板内容全部为自建演示文案（不含真实教辅、个人信息或官方素材）。模板在服务端代码
中注册，不落库；打印任务只保存 ``template_id``、目标与 payload。

- ``departure_handbook``（启程手册）：支持 ``thermal_58`` 与 ``a4``；
- ``a4_sheet``（A4 练习单）：仅支持 ``a4``；
- ``a4`` 渲染输出自包含 HTML（内联 CSS、``@page`` A4、无外部资源/脚本）；
  PDF 导出需要本机 Chromium/Edge（或 ``Q1_PDF_BROWSER``），找不到时不伪造成功，
  返回 ``available=false`` 与稳定原因。
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.s3_ops import thermal

#: 请求 payload 序列化后的最大字节数（UTF-8 JSON）。
MAX_PAYLOAD_BYTES: int = 64 * 1024
#: 打印目标枚举（与迁移 ``print_jobs.target`` 的 CHECK 一致）。
TARGET_THERMAL = "thermal_58"
TARGET_A4 = "a4"
TARGETS: tuple[str, ...] = (TARGET_THERMAL, TARGET_A4)

_HTML_MAX_QUESTIONS: int = 20
_HTML_QUESTION_MAX_CHARS: int = 500


class TemplateError(ValueError):
    """模板、目标或 payload 不合法；``reason`` 是稳定的安全短码（不回显用户内容）。"""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason: str = reason


@dataclass(frozen=True)
class PrintTemplate:
    """内置打印模板定义。"""

    id: str
    name: str
    description: str
    targets: tuple[str, ...]
    normalize: Callable[[Mapping[str, Any]], dict[str, Any]]
    to_lines: Callable[[dict[str, Any]], list[str]] | None
    to_html: Callable[[dict[str, Any]], str]


def _check_fields(payload: Mapping[str, Any], allowed: frozenset[str]) -> None:
    if not isinstance(payload, dict):
        raise TemplateError("payload_not_object")
    for key in payload:
        if not isinstance(key, str) or key not in allowed:
            raise TemplateError("unknown_field")


def _text(payload: Mapping[str, Any], key: str, default: str, max_length: int) -> str:
    """取字符串字段（去除首尾空白；空串/缺省回落默认值；超长拒绝）。"""
    if key not in payload:
        return default
    value = payload[key]
    if not isinstance(value, str):
        raise TemplateError(f"field:{key}")
    if len(value) > max_length:
        raise TemplateError("field_too_long")
    normalized = value.strip()
    return normalized if normalized else default


def _text_list(
    payload: Mapping[str, Any],
    key: str,
    default: list[str],
    *,
    max_items: int,
    max_length: int,
) -> list[str]:
    """取字符串列表字段；缺省用默认清单，显式空数组合法，非字符串/超限拒绝。"""
    if key not in payload:
        return list(default)
    value = payload[key]
    if not isinstance(value, list):
        raise TemplateError(f"field:{key}")
    if len(value) > max_items:
        raise TemplateError("field_too_long")
    result: list[str] = []
    for item in value:
        if not isinstance(item, str):
            raise TemplateError(f"field:{key}")
        if len(item) > max_length:
            raise TemplateError("field_too_long")
        cleaned = item.strip()
        if cleaned:
            result.append(cleaned)
    return result


# ---------------------------------------------------------------------------
# 启程手册（自建演示文案）
# ---------------------------------------------------------------------------

_DEFAULT_GOALS: tuple[str, ...] = (
    "整理今天的笔记，把新学到的概念写下一句话",
    "挑一个知识星点，读一读它的概念与例子",
    "做一组热身小练，圈出还不确定的步骤",
    "把没想通的问题记下来，向问派蒙追问",
    "睡前回看一遍：今天点亮了哪三颗星",
)
_DEFAULT_HANDBOOK_NOTE = "慢一点也没关系，重要的是每一步都知道自己为什么出发。"


def _normalize_handbook(payload: Mapping[str, Any]) -> dict[str, Any]:
    _check_fields(payload, frozenset({"title", "learner", "goals", "notes"}))
    return {
        "title": _text(payload, "title", "冒险启程手册", 40),
        "learner": _text(payload, "learner", "冒险者", 24),
        "goals": _text_list(payload, "goals", list(_DEFAULT_GOALS), max_items=8, max_length=120),
        "notes": _text(payload, "notes", _DEFAULT_HANDBOOK_NOTE, 400),
    }


def _handbook_lines(data: dict[str, Any]) -> list[str]:
    lines: list[str] = [
        str(data["title"]),
        f"致 {data['learner']}",
        "--------------------------------",
        "",
        "【启程清单】",
    ]
    goals = list(data["goals"])
    if goals:
        for index, goal in enumerate(goals, start=1):
            lines.append(f"[ ] {index}. {goal}")
    else:
        lines.append("（还没有清单，按自己的节奏出发）")
    lines.extend(["", "【今日寄语】", str(data["notes"]), "", "--------------------------------"])
    lines.append("派蒙的冒险笔记 · 启程手册")
    return lines


def _page_css() -> str:
    return """
@page { size: A4; margin: 17mm 16mm; }
* { box-sizing: border-box; }
body {
  margin: 0;
  color: #1b2430;
  background: #ffffff;
  font-family: "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", "Source Han Sans SC",
    sans-serif;
  font-size: 12pt;
  line-height: 1.75;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
.page { max-width: 178mm; margin: 0 auto; }
h1 { margin: 0 0 4mm; font-size: 24pt; letter-spacing: 2px; }
.subtitle { margin: 0 0 7mm; color: #526170; font-size: 11pt; }
.section { margin-top: 7mm; }
h2 {
  margin: 0 0 3mm;
  padding-left: 3mm;
  border-left: 3px solid #2f5d8a;
  font-size: 13pt;
}
ol { margin: 0; padding-left: 8mm; }
ol li { margin: 0 0 4mm; break-inside: avoid; }
.checklist { margin: 0; padding-left: 0; list-style: none; }
.checklist li { margin: 0 0 3mm; break-inside: avoid; }
.checklist li::before { content: "□  "; color: #2f5d8a; font-weight: 700; }
.notes {
  padding: 4mm 5mm;
  border: 1px solid #b9c6d4;
  border-radius: 3mm;
  background: #f7fafc;
}
.answer-space {
  min-height: 20mm;
  margin: 2mm 0 1mm;
  border-bottom: 1px dashed #b9c6d4;
}
.meta { color: #526170; font-size: 10pt; }
footer {
  margin-top: 10mm;
  padding-top: 3mm;
  border-top: 1px solid #b9c6d4;
  color: #6b7887;
  font-size: 9pt;
  text-align: center;
}
"""


def _handbook_html(data: dict[str, Any]) -> str:
    title = html.escape(str(data["title"]))
    learner = html.escape(str(data["learner"]))
    note = html.escape(str(data["notes"]))
    goals = list(data["goals"])
    if goals:
        items = "\n".join(f"      <li>{html.escape(str(goal))}</li>" for goal in goals)
        goals_html = f'    <ul class="checklist">\n{items}\n    </ul>'
    else:
        goals_html = '    <p class="meta">还没有清单，按自己的节奏出发。</p>'
    return (
        "<!DOCTYPE html>\n"
        '<html lang="zh-CN">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{title}</title>\n"
        f"<style>{_page_css()}</style>\n"
        "</head>\n"
        "<body>\n"
        '<main class="page">\n'
        f"  <h1>{title}</h1>\n"
        f'  <p class="subtitle">致 {learner} · 把今天的出发写下来</p>\n'
        '  <section class="section">\n'
        "    <h2>启程清单</h2>\n"
        f"{goals_html}\n"
        "  </section>\n"
        '  <section class="section">\n'
        "    <h2>今日寄语</h2>\n"
        f'    <div class="notes">{note}</div>\n'
        "  </section>\n"
        "  <footer>派蒙的冒险笔记 · 启程手册 · 自建演示模板</footer>\n"
        "</main>\n"
        "</body>\n"
        "</html>\n"
    )


_DEFAULT_SHEET_QUESTIONS: tuple[str, ...] = (
    "示例 1：用自己的话解释今天学到的一个概念，并举一个生活中的例子。",
    "示例 2：把一道做错的题重新读一遍，写出卡住的那一步。",
    "示例 3：合上笔记，复述今天最重要的三条收获。",
)
_DEFAULT_SHEET_NOTE = "先独立思考，再对照笔记检查；把仍然不确定的地方圈出来。"


def _normalize_sheet(payload: Mapping[str, Any]) -> dict[str, Any]:
    _check_fields(payload, frozenset({"title", "subtitle", "questions", "notes"}))
    return {
        "title": _text(payload, "title", "今日冒险练习单", 60),
        "subtitle": _text(payload, "subtitle", "自建演示模板 · 把题目换成你自己的内容", 120),
        "questions": _text_list(
            payload,
            "questions",
            list(_DEFAULT_SHEET_QUESTIONS),
            max_items=_HTML_MAX_QUESTIONS,
            max_length=_HTML_QUESTION_MAX_CHARS,
        ),
        "notes": _text(payload, "notes", _DEFAULT_SHEET_NOTE, 1000),
    }


def _sheet_html(data: dict[str, Any]) -> str:
    title = html.escape(str(data["title"]))
    subtitle = html.escape(str(data["subtitle"]))
    notes = html.escape(str(data["notes"]))
    questions = list(data["questions"])
    if questions:
        blocks: list[str] = []
        for question in questions:
            blocks.append(
                "    <li>\n"
                f"      <div>{html.escape(str(question))}</div>\n"
                '      <div class="answer-space"></div>\n'
                "    </li>"
            )
        questions_html = '  <ol class="questions">\n' + "\n".join(blocks) + "\n  </ol>"
    else:
        questions_html = '  <p class="meta">暂无题目，可在 payload.questions 中填写。</p>'
    return (
        "<!DOCTYPE html>\n"
        '<html lang="zh-CN">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{title}</title>\n"
        f"<style>{_page_css()}</style>\n"
        "</head>\n"
        "<body>\n"
        '<main class="page">\n'
        f"  <h1>{title}</h1>\n"
        f'  <p class="subtitle">{subtitle}</p>\n'
        f"{questions_html}\n"
        '  <section class="section notes">\n'
        f"    <strong>提示：</strong>{notes}\n"
        "  </section>\n"
        "  <footer>派蒙的冒险笔记 · A4 练习单 · 自建演示模板</footer>\n"
        "</main>\n"
        "</body>\n"
        "</html>\n"
    )


TEMPLATES: dict[str, PrintTemplate] = {
    "departure_handbook": PrintTemplate(
        id="departure_handbook",
        name="启程手册",
        description="出发前的自建清单与寄语；支持 58mm 热敏与 A4。",
        targets=(TARGET_THERMAL, TARGET_A4),
        normalize=_normalize_handbook,
        to_lines=_handbook_lines,
        to_html=_handbook_html,
    ),
    "a4_sheet": PrintTemplate(
        id="a4_sheet",
        name="A4 练习单",
        description="带作答留白的自建 A4 练习单；支持 HTML 与可选 PDF 导出。",
        targets=(TARGET_A4,),
        normalize=_normalize_sheet,
        to_lines=None,
        to_html=_sheet_html,
    ),
}


def list_templates() -> list[dict[str, Any]]:
    """列出内置模板摘要（公开信息，无用户数据）。"""
    return [
        {
            "id": template.id,
            "name": template.name,
            "description": template.description,
            "targets": list(template.targets),
        }
        for template in TEMPLATES.values()
    ]


def get_template(template_id: str) -> PrintTemplate:
    """按 ID 取模板；不存在抛 ``TemplateError("template_not_found")``。"""
    template = TEMPLATES.get(template_id)
    if template is None:
        raise TemplateError("template_not_found")
    return template


def ensure_target(template_id: str, target: str) -> PrintTemplate:
    """校验模板存在且支持目标；否则抛 ``TemplateError``。"""
    template = get_template(template_id)
    if target not in template.targets:
        raise TemplateError("unsupported_target")
    return template


def _payload_size(payload: Mapping[str, Any]) -> int:
    try:
        text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    except (TypeError, ValueError, RecursionError) as exc:
        raise TemplateError("payload_not_json") from exc
    return len(text.encode("utf-8"))


def validate_payload(template_id: str, payload: Mapping[str, Any]) -> dict[str, Any]:
    """校验 payload（模板字段白名单 + 大小上限）并返回规范化后的字段字典。"""
    template = get_template(template_id)
    if not isinstance(payload, Mapping):
        raise TemplateError("payload_not_object")
    if _payload_size(payload) > MAX_PAYLOAD_BYTES:
        raise TemplateError("payload_too_large")
    return template.normalize(payload)


def render_thermal(template_id: str, payload: Mapping[str, Any]) -> dict[str, Any]:
    """渲染热敏预览结果（位图 + ESC/POS + PNG + 文本行）。"""
    template = ensure_target(template_id, TARGET_THERMAL)
    normalized = validate_payload(template_id, payload)
    if template.to_lines is None:
        raise TemplateError("unsupported_target")
    lines = template.to_lines(normalized)
    bitmap, document = thermal.build_escpos(lines)
    png = thermal.bitmap_to_png(bitmap)
    return {
        "template_id": template_id,
        "target": TARGET_THERMAL,
        "content_type": "application/octet-stream",
        "byte_size": len(document),
        "sha256": hashlib.sha256(document).hexdigest(),
        "width_dots": bitmap.width_dots,
        "height_dots": bitmap.height_dots,
        "lines": lines,
        "escpos_base64": thermal.escpos_base64(document),
        "png_base64": thermal.escpos_base64(png),
        "renderer": bitmap.renderer,
    }


def render_a4(template_id: str, payload: Mapping[str, Any]) -> dict[str, Any]:
    """渲染 A4 模板为自包含 HTML（不调用浏览器）。"""
    template = ensure_target(template_id, TARGET_A4)
    normalized = validate_payload(template_id, payload)
    html_text = template.to_html(normalized)
    encoded = html_text.encode("utf-8")
    return {
        "template_id": template_id,
        "target": TARGET_A4,
        "content_type": "text/html; charset=utf-8",
        "byte_size": len(encoded),
        "sha256": hashlib.sha256(encoded).hexdigest(),
        "html": html_text,
        "pdf_browser_available": detect_pdf_browser() is not None,
    }


def detect_pdf_browser() -> str | None:
    """探测本机可用于 headless 打印 PDF 的 Chromium/Edge 可执行文件。"""
    override = os.environ.get("Q1_PDF_BROWSER")
    if override:
        return override if Path(override).is_file() else None
    for name in (
        "chromium",
        "chromium-browser",
        "google-chrome",
        "google-chrome-stable",
        "msedge",
        "chrome",
    ):
        found = shutil.which(name)
        if found:
            return found
    candidates: list[Path] = []
    for base in (
        os.environ.get("PROGRAMFILES(X86)"),
        os.environ.get("PROGRAMFILES"),
        os.environ.get("LOCALAPPDATA"),
    ):
        if base:
            candidates.extend(
                (
                    Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
                    Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe",
                )
            )
    candidates.extend(
        (
            Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
        )
    )
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def html_to_pdf(
    html_text: str,
    out_pdf: str | os.PathLike[str],
    *,
    browser_path: str | None = None,
    timeout_s: float = 45.0,
) -> dict[str, Any]:
    """调用本机 Chromium/Edge headless 把 HTML 打印为 PDF；不伪造成功。

    返回 ``{"available": bool, "generated": bool, "reason"?: str, "byte_size"?: int,
    "sha256"?: str}``。失败时不保留半成品 PDF，不返回路径或浏览器输出。

    注意：实测 Windows 版 Edge 的 ``--print-to-pdf`` 命令会先退出（返回码 0），
    PDF 文件在随后 1～3 秒才异步落盘（写到同一 ``--user-data-dir`` 后由后台进程
    完成），因此这里在进程退出后继续轮询输出文件，直到出现以 ``%PDF-`` 开头、
    末尾含 ``%%EOF`` 的完整文件或超过 ``timeout_s``。
    """
    browser = browser_path if browser_path is not None else detect_pdf_browser()
    if not browser:
        return {"available": False, "generated": False, "reason": "chromium_not_found"}
    out_path = Path(out_pdf)
    started = time.monotonic()
    data = b""
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="q1-pdf-", ignore_cleanup_errors=True) as temp_dir:
            temp_path = Path(temp_dir)
            html_path = temp_path / "document.html"
            html_path.write_text(html_text, encoding="utf-8")
            if out_path.exists():
                out_path.unlink()
            command = [
                browser,
                "--headless",
                "--disable-gpu",
                "--no-sandbox",
                "--no-first-run",
                "--disable-extensions",
                "--no-pdf-header-footer",
                f"--user-data-dir={temp_path / 'profile'}",
                f"--print-to-pdf={out_path}",
                html_path.as_uri(),
            ]
            completed = subprocess.run(
                command,
                capture_output=True,
                timeout=timeout_s,
                check=False,
            )
            if completed.returncode != 0:
                return {
                    "available": True,
                    "generated": False,
                    "reason": "pdf_render_failed",
                }
            # 必须保持临时目录（HTML 与 profile）存活到后台 Edge 写完 PDF 为止。
            deadline = started + timeout_s
            while time.monotonic() < deadline:
                try:
                    if out_path.is_file():
                        candidate = out_path.read_bytes()
                        if (
                            len(candidate) >= 100
                            and candidate.startswith(b"%PDF-")
                            and b"%%EOF" in candidate[-2048:]
                        ):
                            data = candidate
                            break
                except OSError:
                    pass
                time.sleep(0.1)
    except (OSError, subprocess.SubprocessError):
        return {"available": True, "generated": False, "reason": "pdf_render_failed"}
    if not data:
        try:
            out_path.unlink(missing_ok=True)
        except OSError:
            pass
        return {"available": True, "generated": False, "reason": "pdf_render_failed"}
    return {
        "available": True,
        "generated": True,
        "byte_size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def render_job_result(
    template_id: str,
    target: str,
    payload: Mapping[str, Any],
    *,
    generate_pdf: bool = False,
    pdf_out: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """渲染打印任务结果（内存中的 JSON 结构，不直接接触数据库）。"""
    if target == TARGET_THERMAL:
        return render_thermal(template_id, payload)
    if target == TARGET_A4:
        result = render_a4(template_id, payload)
        if generate_pdf:
            if pdf_out is None:
                raise TemplateError("pdf_out_required")
            result["pdf"] = html_to_pdf(str(result["html"]), pdf_out)
        else:
            result["pdf"] = {
                "available": detect_pdf_browser() is not None,
                "generated": False,
            }
        return result
    raise TemplateError("unsupported_target")


def preview(template_id: str, target: str, payload: Mapping[str, Any]) -> dict[str, Any]:
    """无状态预览：热敏返回位图/ESC-POS/PNG，A4 返回 HTML。"""
    if target == TARGET_THERMAL:
        return render_thermal(template_id, payload)
    if target == TARGET_A4:
        return render_a4(template_id, payload)
    raise TemplateError("unsupported_target")


__all__ = [
    "MAX_PAYLOAD_BYTES",
    "TARGETS",
    "TARGET_A4",
    "TARGET_THERMAL",
    "TEMPLATES",
    "PrintTemplate",
    "TemplateError",
    "detect_pdf_browser",
    "ensure_target",
    "get_template",
    "html_to_pdf",
    "list_templates",
    "preview",
    "render_a4",
    "render_job_result",
    "render_thermal",
    "validate_payload",
]
