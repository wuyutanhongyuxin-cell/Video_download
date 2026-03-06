"""
slide_extract.py — PPT 页面识别与最清晰帧提取（步骤3，最复杂）
批量抽帧 → pHash 换页检测 → 全局去重 → 最清晰帧选取 → 编号图片 + timeline JSON
"""

import json
import shutil
import logging
from pathlib import Path
from tqdm import tqdm

from config import (
    FRAMES_DIR, SLIDES_DIR, FRAME_INTERVAL,
    PHASH_HASH_SIZE, PHASH_THRESHOLD, DEDUP_THRESHOLD,
    MIN_SLIDE_DURATION, SHARPNESS_SAMPLE_COUNT,
)
from utils.video_utils import extract_frames_batch, get_frame_timestamp
from utils.image_utils import (
    compute_phash, compute_hamming_distance,
    is_blank_frame, select_sharpest_frame, is_duplicate_slide,
)

logger = logging.getLogger(__name__)


def extract_slides(video_path, output_dir=None):
    """
    主入口：从屏幕录制视频中提取唯一 PPT 页面。

    完整流程:
      抽帧 → 过滤空白 → 计算哈希 → 检测换页 →
      过滤过短段 → 全局去重 → 选最清晰帧 → 保存

    返回: (slides_dir, timeline_path) 或 (None, None)
    """
    slides_dir = Path(output_dir or SLIDES_DIR)
    slides_dir.mkdir(parents=True, exist_ok=True)

    # 1. 批量抽帧（ffmpeg fps 滤镜，一次性完成）
    logger.info("步骤 3.1: 批量抽帧...")
    frame_paths = extract_frames_batch(
        str(video_path), str(FRAMES_DIR), FRAME_INTERVAL
    )
    if not frame_paths:
        logger.error("抽帧失败，无法继续")
        return None, None

    # 2. 过滤空白帧 + 计算 pHash
    logger.info("步骤 3.2: 过滤空白帧 & 计算哈希...")
    valid = _filter_and_hash(frame_paths)
    if len(valid) < 2:
        logger.error("有效帧不足，无法进行换页检测")
        return None, None

    # 3. pHash 对比相邻帧 → 检测换页
    logger.info("步骤 3.3: 检测 PPT 换页...")
    segments = _detect_page_changes(valid)

    # 4. 过滤过短段（< MIN_SLIDE_DURATION 秒 = 过渡帧）
    before = len(segments)
    segments = [s for s in segments if _get_duration(s) >= MIN_SLIDE_DURATION]
    logger.info(f"过滤过短段: {before} → {len(segments)}")

    # 5. 全局去重（老师翻回旧页面）
    logger.info("步骤 3.4: 全局去重...")
    segments = _deduplicate(segments)
    logger.info(f"去重后: {len(segments)} 个唯一页面")

    # 6. 每个页面选最清晰帧 & 保存
    logger.info("步骤 3.5: 选取最清晰帧...")
    timeline = _save_slides(segments, slides_dir)

    # 7. 保存时间轴 JSON
    timeline_path = slides_dir / "slide_timeline.json"
    _write_json(timeline, timeline_path)

    logger.info(f"完成！共 {len(timeline)} 张幻灯片 → {slides_dir}")
    return str(slides_dir), str(timeline_path)


# ====== 内部函数 ======


def _filter_and_hash(frame_paths):
    """
    过滤空白帧，为有效帧计算 pHash。
    返回: [(路径, pHash, 时间戳), ...]
    """
    valid = []
    for i, fp in enumerate(tqdm(frame_paths, desc="分析帧")):
        if is_blank_frame(fp):
            continue
        h = compute_phash(fp, PHASH_HASH_SIZE)
        if h is not None:
            ts = get_frame_timestamp(i, FRAME_INTERVAL)
            valid.append((fp, h, ts))
    logger.info(f"有效帧: {len(valid)} / {len(frame_paths)}")
    return valid


def _detect_page_changes(valid_frames):
    """
    对比相邻帧 pHash，汉明距离 > 阈值则判定换页。
    返回段落列表: [{"hash": ..., "frames": [(path,hash,ts), ...]}, ...]
    """
    # 第一帧作为第一个段落的起点
    current = {"hash": valid_frames[0][1], "frames": [valid_frames[0]]}
    segments = []

    for i in range(1, len(valid_frames)):
        path, h, ts = valid_frames[i]
        prev_hash = valid_frames[i - 1][1]
        dist = compute_hamming_distance(h, prev_hash)

        if dist > PHASH_THRESHOLD:
            # 换页：关闭当前段，开启新段
            segments.append(current)
            current = {"hash": h, "frames": [(path, h, ts)]}
        else:
            # 同一页：追加到当前段
            current["frames"].append((path, h, ts))

    segments.append(current)  # 别忘了最后一段
    logger.info(f"检测到 {len(segments)} 个页面段落")
    return segments


def _get_duration(segment):
    """计算段落持续时间（秒）。"""
    frames = segment["frames"]
    if len(frames) < 2:
        return FRAME_INTERVAL  # 单帧默认 1 个间隔时长
    return frames[-1][2] - frames[0][2]


def _deduplicate(segments):
    """
    全局去重：用已出现页面的哈希池，
    跳过与旧页面相似的段落（汉明距离 ≤ DEDUP_THRESHOLD）。
    """
    unique = []
    seen_hashes = []
    for seg in segments:
        if is_duplicate_slide(seg["hash"], seen_hashes, DEDUP_THRESHOLD):
            t = seg["frames"][0][2]
            logger.debug(f"跳过重复页面 (t={t:.0f}s)")
            continue
        seen_hashes.append(seg["hash"])
        unique.append(seg)
    return unique


def _save_slides(segments, slides_dir):
    """
    为每个唯一页面段落：
    1. 均匀采样最多 SHARPNESS_SAMPLE_COUNT 帧
    2. 用拉普拉斯方差选出最清晰帧
    3. 保存为 slide_001.png, slide_002.png, ...

    返回: 时间轴数据列表
    """
    timeline = []
    for i, seg in enumerate(segments):
        paths = [f[0] for f in seg["frames"]]

        # 均匀采样（帧数超过上限时才采样）
        sampled = _uniform_sample(paths, SHARPNESS_SAMPLE_COUNT)
        best = select_sharpest_frame(sampled)
        if not best:
            continue

        # 复制最清晰帧 → slide_NNN.png
        slide_name = f"slide_{i + 1:03d}.png"
        shutil.copy2(best, slides_dir / slide_name)

        timeline.append({
            "slide": slide_name,
            "start_time": seg["frames"][0][2],
            "end_time": seg["frames"][-1][2] + FRAME_INTERVAL,
        })
    return timeline


def _uniform_sample(items, max_count):
    """从列表中均匀采样，最多取 max_count 个。"""
    if len(items) <= max_count:
        return items
    step = len(items) / max_count
    return [items[int(step * j)] for j in range(max_count)]


def _write_json(data, path):
    """保存 JSON 文件。"""
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        logger.info(f"时间轴已保存: {path}")
    except Exception as e:
        logger.error(f"保存 JSON 失败: {e}")
