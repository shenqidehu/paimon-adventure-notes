"""可插拔识别器：``Recognizer`` 协议、结果模型、内置确定性 ``mock`` 与注册表。

识别器是纯同步对象：``recognize(page, asset_bytes, context) -> RecognitionResult``。
本模块不依赖数据库或文件系统；由 :mod:`app.repositories.ingest` 在识别事务内调用。
``mock`` 识别器是确定性占位实现（不接入真实 OCR/AI），用于离线测试与人工校对流程。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Protocol

from app.errors import UnprocessableError
from app.schemas.questions import QuestionSubject

#: mock 识别器生成的占位题干文本。
MOCK_STEM_TEXT: str = "[mock] 识别占位题干，请人工校对"
#: mock 识别器生成的占位答案文本。
MOCK_ANSWER: str = "[mock] 待校对"

#: 合法学科值集合（与 ``ingest_batches.subject`` 的 CHECK 一致）。
_SUBJECT_VALUES: frozenset[str] = frozenset(member.value for member in QuestionSubject)


@dataclass(frozen=True)
class RecognizedItem:
    """识别出的单个候选条目：题目草稿 payload、可选 bbox 与置信度（0..1 或 None）。"""

    payload: dict[str, object]
    bbox: dict[str, object] | None = None
    confidence: float | None = None


@dataclass(frozen=True)
class RecognitionResult:
    """一次页面识别的结果：候选条目列表、识别器名称与附加元信息。"""

    items: list[RecognizedItem]
    recognizer: str
    meta: dict[str, object] = field(default_factory=dict)


class Recognizer(Protocol):
    """识别器协议：名称 + 同步识别方法。"""

    name: str

    def recognize(
        self,
        page: dict[str, object],
        asset_bytes: bytes,
        context: dict[str, object],
    ) -> RecognitionResult:
        """识别一页资产，返回候选条目；失败时抛异常（由调用方转成失败状态）。"""
        ...


class MockRecognizer:
    """确定性占位识别器：不读取资产内容，固定返回 1 条待人工校对的题目草稿。

    ``payload`` 的 ``subject`` 取批次学科（``context["subject"]`` 或 ``context["batch"]``
    的 ``subject``，缺失/非法时回退 ``other``）；``question_form="solution"``、
    ``difficulty="basic"``，其余字段交给 ``QuestionCreate`` 的默认值。
    """

    name: str = "mock"

    def recognize(
        self,
        page: dict[str, object],
        asset_bytes: bytes,
        context: dict[str, object],
    ) -> RecognitionResult:
        """返回固定 1 条候选：``bbox=None``、``confidence=0.0``。"""
        subject = _resolve_subject(context)
        payload: dict[str, object] = {
            "subject": subject,
            "question_form": "solution",
            "stem": {
                "text": MOCK_STEM_TEXT,
                "latex": [],
                "figure_refs": [],
            },
            "answer": MOCK_ANSWER,
            "difficulty": "basic",
        }
        return RecognitionResult(
            items=[RecognizedItem(payload=payload, bbox=None, confidence=0.0)],
            recognizer=self.name,
            meta={},
        )


def _resolve_subject(context: Mapping[str, object]) -> str:
    """从识别上下文取批次学科；缺失或非法时回退 ``"other"``。"""
    subject = context.get("subject")
    if not isinstance(subject, str):
        batch = context.get("batch")
        if isinstance(batch, Mapping):
            subject = batch.get("subject")
    if isinstance(subject, str) and subject in _SUBJECT_VALUES:
        return subject
    return QuestionSubject.OTHER.value


#: 识别器注册表：名称 → 无参工厂（每次调用返回新的识别器实例）。
RECOGNIZERS: dict[str, Callable[[], Recognizer]] = {"mock": MockRecognizer}


def register_recognizer(name: str, factory: Callable[[], Recognizer]) -> None:
    """注册/替换一个识别器工厂（``name`` 非空字符串、``factory`` 可调用）。"""
    if not isinstance(name, str) or not name:
        raise ValueError("recognizer name must be a non-empty string")
    if not callable(factory):
        raise TypeError("recognizer factory must be callable")
    RECOGNIZERS[name] = factory


def get_recognizer(name: str) -> Recognizer:
    """按名称取识别器实例；未知名称抛 422 ``UNKNOWN_RECOGNIZER``（不回显名称）。"""
    factory = RECOGNIZERS.get(name) if isinstance(name, str) else None
    if factory is None:
        raise UnprocessableError("UNKNOWN_RECOGNIZER", "Unknown recognizer")
    return factory()


__all__ = [
    "MOCK_ANSWER",
    "MOCK_STEM_TEXT",
    "RECOGNIZERS",
    "MockRecognizer",
    "Recognizer",
    "RecognizedItem",
    "RecognitionResult",
    "get_recognizer",
    "register_recognizer",
]
