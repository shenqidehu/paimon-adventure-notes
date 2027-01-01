"""58mm 热敏位图渲染（384 dots 行宽）与 ESC/POS 位图指令模拟器（纯软件，不接硬件）。

设计要点：

- 行宽固定 ``384`` dots（48 字节/行，MSB 在左，位值 1 表示黑点），对应常见 58mm
  203dpi 热敏打印头；
- 文本位图优先使用环境中已安装的 Pillow + 系统 CJK 字体（本机 ``.venv`` 已装
  Pillow，但本项目未把它写入运行时依赖）；Pillow 或字体不可用时回退到内置
  5x7 点阵字体（仅 ASCII，中文以 ``?`` 占位），核心路径不强制依赖第三方库；
- ESC/POS 仅覆盖本模块生成且模拟器可解析的子集：``ESC @``、``ESC a n``、
  ``ESC E n``、``ESC d n``、``GS v 0`` 光栅位图（按 128 行切块）与 ``GS V`` 切纸；
- 模拟器严格解析该子集，未知/截断指令抛 ``ValueError``，不连接真实打印机；
- PNG 预览由标准库 ``zlib``/``struct`` 直接编码 1-bit 灰度 PNG，不依赖 Pillow。
"""

from __future__ import annotations

import base64
import hashlib
import os
import struct
import zlib
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

#: 58mm 热敏打印头行宽（dots）。
THERMAL_WIDTH_DOTS: int = 384
#: 384 dots 对应的每行字节数（8 dots/字节）。
THERMAL_BYTES_PER_ROW: int = THERMAL_WIDTH_DOTS // 8
#: Pillow 渲染默认字号与行高（像素）。
FONT_SIZE_PX: int = 24
LINE_HEIGHT_PX: int = 30
#: 位图左右/上下留白（像素）。
MARGIN_X_PX: int = 8
MARGIN_Y_PX: int = 10
#: 每个 GS v 0 位图块的最大行数（控制单条指令长度）。
RASTER_CHUNK_ROWS: int = 128

#: 系统 CJK 字体候选（按存在顺序尝试；找不到则回退纯 Python 点阵）。
_FONT_CANDIDATES: tuple[str, ...] = (
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\simsun.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Medium.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
)

#: 纯 Python 回退用的 5x7 点阵（每字符 5 列，列内 bit0..bit6 自上而下为 7 行）。
_FONT_5X7: dict[str, tuple[int, int, int, int, int]] = {
    " ": (0x00, 0x00, 0x00, 0x00, 0x00),
    "!": (0x00, 0x00, 0x5F, 0x00, 0x00),
    '"': (0x00, 0x07, 0x00, 0x07, 0x00),
    "#": (0x14, 0x7F, 0x14, 0x7F, 0x14),
    "&": (0x36, 0x49, 0x55, 0x22, 0x50),
    "'": (0x00, 0x05, 0x03, 0x00, 0x00),
    "(": (0x00, 0x1C, 0x22, 0x41, 0x00),
    ")": (0x00, 0x41, 0x22, 0x1C, 0x00),
    "*": (0x14, 0x08, 0x3E, 0x08, 0x14),
    "+": (0x08, 0x08, 0x3E, 0x08, 0x08),
    ",": (0x00, 0x50, 0x30, 0x00, 0x00),
    "-": (0x08, 0x08, 0x08, 0x08, 0x08),
    ".": (0x00, 0x60, 0x60, 0x00, 0x00),
    "/": (0x20, 0x10, 0x08, 0x04, 0x02),
    "0": (0x3E, 0x51, 0x49, 0x45, 0x3E),
    "1": (0x00, 0x42, 0x7F, 0x40, 0x00),
    "2": (0x42, 0x61, 0x51, 0x49, 0x46),
    "3": (0x21, 0x41, 0x45, 0x4B, 0x31),
    "4": (0x18, 0x14, 0x12, 0x7F, 0x10),
    "5": (0x27, 0x45, 0x45, 0x45, 0x39),
    "6": (0x3C, 0x4A, 0x49, 0x49, 0x30),
    "7": (0x01, 0x71, 0x09, 0x05, 0x03),
    "8": (0x36, 0x49, 0x49, 0x49, 0x36),
    "9": (0x06, 0x49, 0x49, 0x29, 0x1E),
    ":": (0x00, 0x36, 0x36, 0x00, 0x00),
    "<": (0x08, 0x14, 0x22, 0x41, 0x00),
    "=": (0x14, 0x14, 0x14, 0x14, 0x14),
    ">": (0x00, 0x41, 0x22, 0x14, 0x08),
    "?": (0x02, 0x01, 0x51, 0x09, 0x06),
    "A": (0x7E, 0x11, 0x11, 0x11, 0x7E),
    "B": (0x7F, 0x49, 0x49, 0x49, 0x36),
    "C": (0x3E, 0x41, 0x41, 0x41, 0x22),
    "D": (0x7F, 0x41, 0x41, 0x22, 0x1C),
    "E": (0x7F, 0x49, 0x49, 0x49, 0x41),
    "F": (0x7F, 0x09, 0x09, 0x09, 0x01),
    "G": (0x3E, 0x41, 0x49, 0x49, 0x7A),
    "H": (0x7F, 0x08, 0x08, 0x08, 0x7F),
    "I": (0x00, 0x41, 0x7F, 0x41, 0x00),
    "J": (0x20, 0x40, 0x41, 0x3F, 0x01),
    "K": (0x7F, 0x08, 0x14, 0x22, 0x41),
    "L": (0x7F, 0x40, 0x40, 0x40, 0x40),
    "M": (0x7F, 0x02, 0x0C, 0x02, 0x7F),
    "N": (0x7F, 0x04, 0x08, 0x10, 0x7F),
    "O": (0x3E, 0x41, 0x41, 0x41, 0x3E),
    "P": (0x7F, 0x09, 0x09, 0x09, 0x06),
    "Q": (0x3E, 0x41, 0x51, 0x21, 0x5E),
    "R": (0x7F, 0x09, 0x19, 0x29, 0x46),
    "S": (0x46, 0x49, 0x49, 0x49, 0x31),
    "T": (0x01, 0x01, 0x7F, 0x01, 0x01),
    "U": (0x3F, 0x40, 0x40, 0x40, 0x3F),
    "V": (0x1F, 0x20, 0x40, 0x20, 0x1F),
    "W": (0x3F, 0x40, 0x38, 0x40, 0x3F),
    "X": (0x63, 0x14, 0x08, 0x14, 0x63),
    "Y": (0x07, 0x08, 0x70, 0x08, 0x07),
    "Z": (0x61, 0x51, 0x49, 0x45, 0x43),
    "[": (0x00, 0x7F, 0x41, 0x41, 0x00),
    "]": (0x00, 0x41, 0x41, 0x7F, 0x00),
    "_": (0x40, 0x40, 0x40, 0x40, 0x40),
}

_ESC = 0x1B
_GS = 0x1D


@dataclass(frozen=True)
class ThermalBitmap:
    """1-bit 热敏位图：``rows`` 中每行 ``width_dots / 8`` 字节，位值 1 为黑点。"""

    width_dots: int
    height_dots: int
    rows: tuple[bytes, ...]
    renderer: str = "plain"

    def __post_init__(self) -> None:
        if self.width_dots <= 0 or self.width_dots % 8 != 0:
            raise ValueError("width_dots must be a positive multiple of 8")
        row_bytes = self.width_dots // 8
        if len(self.rows) != self.height_dots:
            raise ValueError("rows length must equal height_dots")
        for row in self.rows:
            if len(row) != row_bytes:
                raise ValueError("each row must have width_dots / 8 bytes")

    @property
    def row_bytes(self) -> int:
        """每行字节数。"""
        return self.width_dots // 8

    @property
    def byte_size(self) -> int:
        """位图原始数据字节数（不含 ESC/POS 指令头）。"""
        return self.height_dots * self.row_bytes

    @property
    def black_dots(self) -> int:
        """黑点总数（用于断言位图非空）。"""
        return sum(byte.bit_count() for row in self.rows for byte in row)

    def data(self) -> bytes:
        """按行拼接的原始位图字节。"""
        return b"".join(self.rows)


@dataclass(frozen=True)
class EscPosSimulation:
    """ESC/POS 字节流模拟解析结果（只覆盖本模块使用的指令子集）。"""

    commands: tuple[str, ...]
    init_seen: bool
    alignments: tuple[int, ...]
    bold_settings: tuple[int, ...]
    feeds: int
    cut: bool
    bitmap_width_dots: int | None
    bitmap_height_dots: int
    rows: tuple[bytes, ...]


def _sanitize_line(line: object) -> str:
    """把一行文本规范化为单行（去掉换行/制表符等控制排版）。"""
    return str(line).replace("\r", " ").replace("\n", " ").replace("\t", "    ")


@lru_cache(maxsize=2)
def _load_pillow(font_size: int) -> tuple[Any, Any, Any] | None:
    """加载 Pillow 与第一个可用 CJK 字体；不可用返回 ``None``。"""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except Exception:
        return None
    for candidate in _FONT_CANDIDATES:
        if not os.path.isfile(candidate):
            continue
        try:
            font = ImageFont.truetype(candidate, font_size)
        except Exception:
            continue
        return Image, ImageDraw, font
    return None


def _wrap_pillow_line(text: str, font: Any, max_width: int) -> list[str]:
    """按实际像素宽度贪心换行（空行保留为空串）。"""
    if not text:
        return [""]
    wrapped: list[str] = []
    current = ""
    for char in text:
        candidate = current + char
        if current and font.getlength(candidate) > max_width:
            wrapped.append(current)
            current = char
        else:
            current = candidate
    wrapped.append(current)
    return wrapped


def _render_with_pillow(
    lines: Sequence[str], width_dots: int, pil: tuple[Any, Any, Any]
) -> ThermalBitmap | None:
    """用 Pillow + CJK 字体渲染文本位图；失败返回 ``None`` 交给纯 Python 回退。"""
    image_module, draw_module, font = pil
    row_bytes = width_dots // 8
    max_text_width = max(1, width_dots - 2 * MARGIN_X_PX)
    try:
        wrapped: list[str] = []
        for line in lines:
            wrapped.extend(_wrap_pillow_line(_sanitize_line(line), font, max_text_width))
        if not wrapped:
            wrapped = [""]
        height = len(wrapped) * LINE_HEIGHT_PX + 2 * MARGIN_Y_PX
        image = image_module.new("L", (width_dots, height), 255)
        draw = draw_module.Draw(image)
        for index, text in enumerate(wrapped):
            if text:
                draw.text(
                    (MARGIN_X_PX, MARGIN_Y_PX + index * LINE_HEIGHT_PX),
                    text,
                    font=font,
                    fill=0,
                )
        data = image.tobytes()
    except Exception:
        return None
    rows: list[bytes] = []
    for y in range(height):
        row = bytearray(row_bytes)
        base = y * width_dots
        for x in range(width_dots):
            if data[base + x] < 128:
                row[x >> 3] |= 1 << (7 - (x & 7))
        rows.append(bytes(row))
    return ThermalBitmap(
        width_dots=width_dots, height_dots=height, rows=tuple(rows), renderer="pillow"
    )


def _glyph_for(char: str) -> tuple[int, int, int, int, int]:
    """取 ASCII 字符的 5x7 字模（小写转大写；未知/非 ASCII 用 ``?``）。"""
    key = char.upper() if "a" <= char <= "z" else char
    return _FONT_5X7.get(key, _FONT_5X7["?"])


def _render_plain(lines: Sequence[str], width_dots: int) -> ThermalBitmap:
    """纯 Python 5x7 点阵回退渲染（不依赖 Pillow；非 ASCII 以 ``?`` 占位）。"""
    row_bytes = width_dots // 8
    cell_w = 6
    cell_h = 8
    margin_x = 8
    margin_y = 8
    max_cells = max(1, (width_dots - 2 * margin_x) // cell_w)
    wrapped: list[list[tuple[str, int]]] = []
    for line in lines:
        row_cells: list[tuple[str, int]] = []
        used = 0
        for char in _sanitize_line(line):
            cells = 2 if ord(char) > 127 else 1
            if used + cells > max_cells:
                wrapped.append(row_cells)
                row_cells = []
                used = 0
            row_cells.append((char, cells))
            used += cells
        wrapped.append(row_cells)
    if not wrapped:
        wrapped = [[]]
    height = len(wrapped) * cell_h + 2 * margin_y
    canvas = [bytearray(row_bytes) for _ in range(height)]
    for line_index, cells in enumerate(wrapped):
        cell_x = 0
        base_y = margin_y + line_index * cell_h
        for char, cell_count in cells:
            glyph = _glyph_for(char)
            base_x = margin_x + cell_x * cell_w
            for col_index, col_bits in enumerate(glyph):
                for bit in range(7):
                    if col_bits & (1 << bit):
                        x = base_x + col_index
                        y = base_y + bit
                        if 0 <= x < width_dots and y < height:
                            canvas[y][x >> 3] |= 1 << (7 - (x & 7))
            cell_x += cell_count
    return ThermalBitmap(
        width_dots=width_dots,
        height_dots=height,
        rows=tuple(bytes(row) for row in canvas),
        renderer="plain",
    )


def render_lines_to_bitmap(
    lines: Sequence[str], *, width_dots: int = THERMAL_WIDTH_DOTS
) -> ThermalBitmap:
    """把若干行文本渲染为 1-bit 热敏位图（行宽默认 384 dots）。

    优先 Pillow + 系统 CJK 字体；不可用时回退内置 5x7 点阵。空列表也至少生成一行高的
    留白位图。``width_dots`` 必须是 8 的倍数（默认 384）。

    异常:
        ``ValueError``：``width_dots`` 不是正数或不是 8 的倍数。
    """
    if width_dots <= 0 or width_dots % 8 != 0:
        raise ValueError("width_dots must be a positive multiple of 8")
    clean_lines = [_sanitize_line(line) for line in lines]
    if not clean_lines:
        clean_lines = [""]
    pil = _load_pillow(FONT_SIZE_PX)
    if pil is not None:
        bitmap = _render_with_pillow(clean_lines, width_dots, pil)
        if bitmap is not None and bitmap.black_dots > 0:
            return bitmap
    return _render_plain(clean_lines, width_dots)


def encode_raster_bitmap(bitmap: ThermalBitmap, *, chunk_rows: int = RASTER_CHUNK_ROWS) -> bytes:
    """把位图编码为 ``GS v 0``（光栅位图）指令块序列。

    每块格式：``1D 76 30 00 xL xH yL yH + 行数据``；``m=0``（正常密度），
    ``xL/xH`` 为每行字节数（384 dots → 48 → ``30 00``），``yL/yH`` 为块行数。
    """
    if chunk_rows <= 0 or chunk_rows > 0xFFFF:
        raise ValueError("chunk_rows must be between 1 and 65535")
    row_bytes = bitmap.row_bytes
    if row_bytes > 0xFFFF:
        raise ValueError("bitmap width too large")
    out = bytearray()
    for start in range(0, bitmap.height_dots, chunk_rows):
        chunk = bitmap.rows[start : start + chunk_rows]
        height = len(chunk)
        if height == 0:
            break
        out += bytes(
            (
                0x1D,
                0x76,
                0x30,
                0x00,
                row_bytes & 0xFF,
                (row_bytes >> 8) & 0xFF,
                height & 0xFF,
                (height >> 8) & 0xFF,
            )
        )
        for row in chunk:
            out += row
    return bytes(out)


def build_escpos(
    lines: Sequence[str], *, width_dots: int = THERMAL_WIDTH_DOTS
) -> tuple[ThermalBitmap, bytes]:
    """生成完整 ESC/POS 文档字节：初始化 → 左对齐/取消加粗 → 位图 → 走纸 → 切纸。"""
    bitmap = render_lines_to_bitmap(lines, width_dots=width_dots)
    document = (
        b"\x1b\x40"
        + b"\x1b\x61\x00"
        + b"\x1b\x45\x00"
        + encode_raster_bitmap(bitmap)
        + b"\x1b\x64\x03"
        + b"\x1d\x56\x41\x00"
    )
    return bitmap, document


def escpos_base64(data: bytes) -> str:
    """把 ESC/POS 字节编码为 base64 字符串（JSON 传输/模拟器输入）。"""
    return base64.b64encode(data).decode("ascii")


def simulate_escpos(data: bytes | bytearray | memoryview) -> EscPosSimulation:
    """严格解析本模块生成的 ESC/POS 子集并还原位图，不连接任何硬件。

    异常:
        ``TypeError``：输入不是 bytes-like。
        ``ValueError``：包含未支持指令、指令截断、位图尺寸非法或位图宽度变化。
    """
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise TypeError("data must be bytes-like")
    raw = bytes(data)
    commands: list[str] = []
    alignments: list[int] = []
    bold_settings: list[int] = []
    rows: list[bytes] = []
    feed_lines = 0
    init_seen = False
    cut = False
    width_dots: int | None = None
    index = 0
    length = len(raw)
    while index < length:
        byte = raw[index]
        if byte == _ESC:
            if index + 1 >= length:
                raise ValueError("truncated ESC command")
            command = raw[index + 1]
            if command == 0x40:
                init_seen = True
                commands.append("init")
                index += 2
            elif command in (0x61, 0x45, 0x64):
                if index + 2 >= length:
                    raise ValueError("truncated ESC command")
                value = raw[index + 2]
                if command == 0x61:
                    alignments.append(value)
                    commands.append(f"align:{value}")
                elif command == 0x45:
                    bold_settings.append(value)
                    commands.append(f"bold:{value}")
                else:
                    feed_lines += value
                    commands.append(f"feed:{value}")
                index += 3
            else:
                raise ValueError(f"unsupported ESC command 0x{command:02x}")
        elif byte == _GS:
            if index + 1 >= length:
                raise ValueError("truncated GS command")
            command = raw[index + 1]
            if command == 0x76:
                if index + 8 > length:
                    raise ValueError("truncated raster header")
                if raw[index + 2] != 0x30 or raw[index + 3] != 0x00:
                    raise ValueError("unsupported raster mode")
                row_bytes = raw[index + 4] | (raw[index + 5] << 8)
                height = raw[index + 6] | (raw[index + 7] << 8)
                if row_bytes <= 0 or height <= 0:
                    raise ValueError("invalid raster size")
                total = row_bytes * height
                start = index + 8
                if start + total > length:
                    raise ValueError("truncated raster data")
                chunk = raw[start : start + total]
                chunk_width = row_bytes * 8
                if width_dots is not None and width_dots != chunk_width:
                    raise ValueError("raster width changed between chunks")
                width_dots = chunk_width
                for row_index in range(height):
                    offset = row_index * row_bytes
                    rows.append(chunk[offset : offset + row_bytes])
                commands.append(f"raster:{chunk_width}x{height}")
                index = start + total
            elif command == 0x56:
                if index + 2 >= length:
                    raise ValueError("truncated cut command")
                mode = raw[index + 2]
                if mode in (0x00, 0x01, 0x30, 0x31):
                    index += 3
                elif mode in (0x41, 0x42):
                    if index + 3 >= length:
                        raise ValueError("truncated cut command")
                    index += 4
                else:
                    raise ValueError("unsupported cut mode")
                cut = True
                commands.append("cut")
            else:
                raise ValueError(f"unsupported GS command 0x{command:02x}")
        else:
            raise ValueError(f"unsupported ESC/POS byte 0x{byte:02x}")
    return EscPosSimulation(
        commands=tuple(commands),
        init_seen=init_seen,
        alignments=tuple(alignments),
        bold_settings=tuple(bold_settings),
        feeds=feed_lines,
        cut=cut,
        bitmap_width_dots=width_dots,
        bitmap_height_dots=len(rows),
        rows=tuple(rows),
    )


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    """构造一个 PNG chunk（长度 + 类型 + 数据 + CRC32）。"""
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def bitmap_to_png(bitmap: ThermalBitmap) -> bytes:
    """把 1-bit 位图编码为 PNG 预览（灰度 1-bit；黑点=0，白底=1）。

    仅使用标准库，且要求 ``width_dots`` 是 8 的倍数（默认 384 满足）。
    """
    if bitmap.width_dots % 8 != 0:
        raise ValueError("bitmap width must be a multiple of 8")
    raw_rows = bytearray()
    for row in bitmap.rows:
        raw_rows.append(0)  # PNG 行过滤类型 0（None）
        raw_rows.extend(byte ^ 0xFF for byte in row)  # 位值 1=黑点 → PNG 灰度 1=白
    header = struct.pack(">IIBBBBB", bitmap.width_dots, bitmap.height_dots, 1, 0, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", header)
        + _png_chunk(b"IDAT", zlib.compress(bytes(raw_rows), 9))
        + _png_chunk(b"IEND", b"")
    )


def sha256_hex(data: bytes) -> str:
    """返回字节的 SHA-256 小写十六进制。"""
    return hashlib.sha256(data).hexdigest()


__all__ = [
    "FONT_SIZE_PX",
    "LINE_HEIGHT_PX",
    "MARGIN_X_PX",
    "MARGIN_Y_PX",
    "RASTER_CHUNK_ROWS",
    "THERMAL_BYTES_PER_ROW",
    "THERMAL_WIDTH_DOTS",
    "EscPosSimulation",
    "ThermalBitmap",
    "bitmap_to_png",
    "build_escpos",
    "encode_raster_bitmap",
    "escpos_base64",
    "render_lines_to_bitmap",
    "sha256_hex",
    "simulate_escpos",
]
