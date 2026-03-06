"""
build_ppt.py — 组装 PPTX 文档（步骤4）
将提取的幻灯片图片 + 转录文字合成为一份完整的 PPTX。
每页：图片铺满整页（全幅背景），备注栏写入对应时间段的转录。
"""

import json
import re
import logging
from pathlib import Path

from config import (
    SLIDES_DIR, TRANSCRIPT_DIR, OUTPUT_DIR,
    PPTX_WIDTH_INCHES, PPTX_HEIGHT_INCHES,
)

logger = logging.getLogger(__name__)


def build_pptx(slides_dir=None, srt_path=None,
               timeline_path=None, output_path=None):
    """
    主入口：生成 PPTX 文件。

    参数:
        slides_dir:    幻灯片图片目录（含 slide_001.png ...）
        srt_path:      SRT 字幕文件路径（可选，None 则不加备注）
        timeline_path: slide_timeline.json 路径
        output_path:   输出 PPTX 路径
    返回:
        PPTX 文件路径，失败返回 None
    """
    slides_dir = Path(slides_dir or SLIDES_DIR)
    output = Path(output_path or (OUTPUT_DIR / "lecture_slides.pptx"))
    timeline_path = Path(timeline_path or (slides_dir / "slide_timeline.json"))

    # 1. 读取时间轴
    timeline = _load_timeline(timeline_path)
    if not timeline:
        logger.error("时间轴为空或加载失败，无法生成 PPTX")
        return None

    # 2. 读取 SRT 转录（可选）
    srt_segments = []
    if srt_path and Path(srt_path).exists():
        srt_segments = _parse_srt(srt_path)
        logger.info(f"已加载 {len(srt_segments)} 段转录文本")
    else:
        logger.info("无 SRT 文件，PPTX 将不包含备注")

    # 3. 生成 PPTX
    result = _create_pptx(slides_dir, timeline, srt_segments, output)
    return result


def _load_timeline(timeline_path):
    """加载 slide_timeline.json。"""
    try:
        with open(timeline_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        logger.info(f"时间轴: {len(data)} 张幻灯片")
        return data
    except Exception as e:
        logger.error(f"读取时间轴失败: {e}")
        return []


def _parse_srt(srt_path):
    """
    解析 SRT 字幕文件。
    返回: [{"start": float, "end": float, "text": str}, ...]
    """
    segments = []
    try:
        with open(srt_path, "r", encoding="utf-8") as f:
            content = f.read()
    except Exception as e:
        logger.error(f"读取 SRT 文件失败: {e}")
        return []

    # SRT 格式: 序号\n时间行\n文本\n空行
    blocks = re.split(r"\n\n+", content.strip())
    for block in blocks:
        lines = block.strip().split("\n")
        if len(lines) < 2:
            continue
        time_match = re.match(
            r"(\d{2}:\d{2}:\d{2},\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2},\d{3})",
            lines[1]
        )
        if not time_match:
            continue
        start = _srt_time_to_seconds(time_match.group(1))
        end = _srt_time_to_seconds(time_match.group(2))
        text = "\n".join(lines[2:]).strip()
        if text:
            segments.append({"start": start, "end": end, "text": text})
    return segments


def _srt_time_to_seconds(time_str):
    """SRT 时间格式 HH:MM:SS,mmm → 秒（float）。"""
    h, m, rest = time_str.split(":")
    s, ms = rest.split(",")
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000


def _match_transcript(slide_entry, srt_segments):
    """
    根据时间轴匹配：找出该幻灯片时间段内的所有转录文本。
    将匹配到的文本拼接为一段完整的备注。
    """
    start = slide_entry["start_time"]
    end = slide_entry["end_time"]
    matched = []
    for seg in srt_segments:
        # 转录段与幻灯片时间段有交集就算匹配
        if seg["end"] <= start:
            continue
        if seg["start"] >= end:
            break  # SRT 按时间排序，后面的更晚，可以提前退出
        matched.append(seg["text"])
    return "\n".join(matched)


def _create_pptx(slides_dir, timeline, srt_segments, output_path):
    """
    核心：用 python-pptx 生成 PPTX 文件。
    每页一张图片铺满 + 备注栏写入转录文字。
    """
    try:
        from pptx import Presentation
        from pptx.util import Inches
    except ImportError:
        logger.error("请安装 python-pptx: pip install python-pptx")
        return None

    prs = Presentation()
    # 设置 16:9 宽屏尺寸
    prs.slide_width = Inches(PPTX_WIDTH_INCHES)
    prs.slide_height = Inches(PPTX_HEIGHT_INCHES)
    # 使用空白版式（无占位符）
    blank_layout = prs.slide_layouts[6]

    for entry in timeline:
        slide_path = slides_dir / entry["slide"]
        if not slide_path.exists():
            logger.warning(f"图片不存在，跳过: {slide_path}")
            continue

        # 添加空白页
        slide = prs.slides.add_slide(blank_layout)

        # 图片铺满整页（全幅背景）
        slide.shapes.add_picture(
            str(slide_path),
            left=Inches(0), top=Inches(0),
            width=prs.slide_width, height=prs.slide_height,
        )

        # 匹配并写入备注栏
        notes = _match_transcript(entry, srt_segments)
        if notes:
            notes_slide = slide.notes_slide
            notes_slide.notes_text_frame.text = notes

    # 保存文件
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        prs.save(str(output_path))
        logger.info(f"PPTX 已生成: {output_path} ({len(timeline)} 页)")
        return str(output_path)
    except Exception as e:
        logger.error(f"保存 PPTX 失败: {e}")
        return None
