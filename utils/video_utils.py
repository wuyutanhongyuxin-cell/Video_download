"""
video_utils.py — ffmpeg 封装工具
提供音频提取、批量截帧等功能，统一通过 subprocess 调用 ffmpeg。
"""

from __future__ import annotations

import subprocess
import logging
from pathlib import Path

logger = logging.getLogger(__name__)


def check_ffmpeg():
    """检查系统是否安装了 ffmpeg。"""
    try:
        result = subprocess.run(
            ["ffmpeg", "-version"],
            capture_output=True, text=True, timeout=10
        )
        return result.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired):
        logger.error("未找到 ffmpeg，请先安装: https://ffmpeg.org/download.html")
        return False


def get_video_duration(video_path: str) -> float:
    """
    获取视频时长（秒）。
    用 ffprobe 读取，失败返回 0.0。
    """
    try:
        result = subprocess.run(
            [
                "ffprobe",
                "-v", "quiet",                          # 静默模式
                "-show_entries", "format=duration",      # 只取时长
                "-of", "default=noprint_wrappers=1:nokey=1",
                str(video_path)
            ],
            capture_output=True, text=True, timeout=30
        )
        return float(result.stdout.strip())
    except (subprocess.TimeoutExpired, ValueError, FileNotFoundError) as e:
        logger.error(f"获取视频时长失败: {video_path}, 错误: {e}")
        return 0.0


def extract_audio(video_path: str, output_path: str,
                  sample_rate: int = 16000, channels: int = 1) -> bool:
    """
    从视频中提取音频，转为 WAV 格式。

    参数:
        video_path:  输入视频路径
        output_path: 输出 WAV 路径
        sample_rate: 采样率（默认 16kHz，Whisper 要求）
        channels:    声道数（默认单声道）
    返回:
        是否成功
    """
    try:
        cmd = [
            "ffmpeg", "-y",                  # 覆盖已有文件
            "-i", str(video_path),           # 输入
            "-vn",                           # 不要视频流
            "-acodec", "pcm_s16le",          # 16位 PCM 编码
            "-ar", str(sample_rate),         # 采样率
            "-ac", str(channels),            # 声道数
            str(output_path)
        ]
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=600
        )
        if result.returncode != 0:
            logger.error(f"音频提取失败: {result.stderr[-500:]}")
            return False
        logger.info(f"音频已保存: {output_path}")
        return True
    except (subprocess.TimeoutExpired, FileNotFoundError) as e:
        logger.error(f"音频提取异常: {e}")
        return False


def extract_frames_batch(video_path: str, output_dir: str,
                         interval: int = 2,
                         image_format: str = "png") -> list[str]:
    """
    批量抽帧：每隔 interval 秒抽取一帧。

    使用 ffmpeg 的 fps 滤镜一次性抽取所有帧，
    而不是逐帧调用 ffmpeg（性能差距巨大）。

    参数:
        video_path:   输入视频路径
        output_dir:   帧图片输出目录
        interval:     抽帧间隔（秒）
        image_format: 输出图片格式（png/jpg）
    返回:
        抽取的帧文件路径列表（按时间排序）
    """
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    # 输出文件名模式: frame_000001.png, frame_000002.png, ...
    pattern = str(out / f"frame_%06d.{image_format}")
    fps_value = f"1/{interval}"  # 例如 "1/2" = 每2秒1帧

    try:
        cmd = [
            "ffmpeg", "-y",
            "-i", str(video_path),
            "-vf", f"fps={fps_value}",       # fps 滤镜批量抽帧
            "-q:v", "2",                      # 图片质量（1最好，31最差）
            pattern
        ]
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=1800  # 30分钟超时
        )
        if result.returncode != 0:
            logger.error(f"批量抽帧失败: {result.stderr[-500:]}")
            return []
    except (subprocess.TimeoutExpired, FileNotFoundError) as e:
        logger.error(f"批量抽帧异常: {e}")
        return []

    # 收集输出文件并按文件名排序（即按时间顺序）
    frames = sorted(out.glob(f"frame_*.{image_format}"))
    frame_paths = [str(f) for f in frames]
    logger.info(f"共抽取 {len(frame_paths)} 帧 (间隔 {interval}s)")
    return frame_paths


def get_frame_timestamp(frame_index: int, interval: int = 2) -> float:
    """
    根据帧序号计算对应的视频时间戳（秒）。

    参数:
        frame_index: 帧序号（从 0 开始）
        interval:    抽帧间隔（秒）
    返回:
        时间戳（秒）
    """
    return frame_index * interval


def format_timestamp(seconds: float) -> str:
    """
    将秒数格式化为 HH:MM:SS 字符串。
    例如: 3661.5 → "01:01:01"
    """
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    return f"{h:02d}:{m:02d}:{s:02d}"
