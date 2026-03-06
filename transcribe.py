"""
transcribe.py — 语音转文字（步骤2）
从视频提取音频 → faster-whisper 转录 → 输出 txt + srt
"""

import logging
from pathlib import Path

from config import (
    AUDIO_DIR, TRANSCRIPT_DIR, AUDIO_SAMPLE_RATE, AUDIO_CHANNELS,
    WHISPER_MODEL, WHISPER_LANGUAGE, WHISPER_BEAM_SIZE, WHISPER_VAD_FILTER,
)
from utils.video_utils import extract_audio

logger = logging.getLogger(__name__)


def transcribe_video(video_path, output_dir=None):
    """
    主入口：从视频提取音频并转录为中文文本。

    返回: (txt_path, srt_path) 或 (None, None) 失败时
    """
    out_dir = Path(output_dir or TRANSCRIPT_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. 提取音频为 16kHz 单声道 WAV
    audio_path = Path(AUDIO_DIR) / "audio.wav"
    audio_path.parent.mkdir(parents=True, exist_ok=True)

    logger.info("步骤 2.1: 提取音频...")
    if not extract_audio(str(video_path), str(audio_path),
                         AUDIO_SAMPLE_RATE, AUDIO_CHANNELS):
        logger.error("音频提取失败")
        return None, None

    # 2. 运行 Whisper 转录
    logger.info("步骤 2.2: 语音识别（首次运行需下载模型，可能较慢）...")
    segments = _run_whisper(str(audio_path))
    if segments is None:
        return None, None

    # 3. 保存结果
    txt_path = out_dir / "transcript.txt"
    srt_path = out_dir / "transcript.srt"
    _save_txt(segments, txt_path)
    _save_srt(segments, srt_path)

    logger.info(f"转录完成: {len(segments)} 段文本")
    return str(txt_path), str(srt_path)


def _run_whisper(audio_path):
    """
    运行 faster-whisper 模型。
    自动检测 GPU，不可用则回退 CPU + int8 量化。

    返回: [{"start": float, "end": float, "text": str}, ...] 或 None
    """
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        logger.error("请安装 faster-whisper: pip install faster-whisper")
        return None

    # 先尝试 GPU，失败自动回退 CPU
    model = _load_whisper_model()
    if model is None:
        return None

    try:
        segments_gen, info = model.transcribe(
            audio_path,
            language=WHISPER_LANGUAGE,
            beam_size=WHISPER_BEAM_SIZE,
            vad_filter=WHISPER_VAD_FILTER,
        )
        logger.info(
            f"语言: {info.language} (置信度 {info.language_probability:.2f})"
        )
        # 收集转录段落（带进度显示）
        return _collect_segments(segments_gen)
    except Exception as e:
        logger.error(f"Whisper 转录出错: {e}")
        return None


def _load_whisper_model():
    """加载 Whisper 模型，GPU 优先，失败回退 CPU。"""
    from faster_whisper import WhisperModel

    # 尝试 CUDA（GPU）
    try:
        model = WhisperModel(
            WHISPER_MODEL, device="cuda", compute_type="float16"
        )
        logger.info(f"已加载模型 {WHISPER_MODEL} (GPU float16)")
        return model
    except Exception:
        pass

    # 回退到 CPU + int8
    try:
        model = WhisperModel(
            WHISPER_MODEL, device="cpu", compute_type="int8"
        )
        logger.info(f"已加载模型 {WHISPER_MODEL} (CPU int8，速度较慢)")
        return model
    except Exception as e:
        logger.error(f"模型加载失败: {e}")
        return None


def _collect_segments(segments_gen):
    """从生成器收集所有转录段落，带 tqdm 进度条。"""
    from tqdm import tqdm
    segments = []
    for seg in tqdm(segments_gen, desc="转录中"):
        segments.append({
            "start": seg.start,
            "end": seg.end,
            "text": seg.text.strip(),
        })
    return segments


def _save_txt(segments, output_path):
    """保存带时间戳的纯文本转录。"""
    try:
        with open(output_path, "w", encoding="utf-8") as f:
            for seg in segments:
                ts = _format_time_range(seg["start"], seg["end"])
                f.write(f"{ts}  {seg['text']}\n")
        logger.info(f"TXT 已保存: {output_path}")
    except Exception as e:
        logger.error(f"保存 TXT 失败: {e}")


def _save_srt(segments, output_path):
    """保存 SRT 字幕格式。"""
    try:
        with open(output_path, "w", encoding="utf-8") as f:
            for i, seg in enumerate(segments, 1):
                start = _format_srt_time(seg["start"])
                end = _format_srt_time(seg["end"])
                f.write(f"{i}\n{start} --> {end}\n{seg['text']}\n\n")
        logger.info(f"SRT 已保存: {output_path}")
    except Exception as e:
        logger.error(f"保存 SRT 失败: {e}")


def _format_srt_time(seconds):
    """秒 → SRT 时间格式 HH:MM:SS,mmm"""
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int((seconds % 1) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _format_time_range(start, end):
    """格式化时间区间，用于 TXT 输出。"""
    return f"[{_format_srt_time(start)} --> {_format_srt_time(end)}]"
