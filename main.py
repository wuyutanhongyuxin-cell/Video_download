"""
main.py — 一键运行全流程编排
支持 --url 从头跑（下载→转录→提取→生成），
也支持 --teacher/--screen 跳过下载步骤。
自动检测已有输出，实现断点续跑。
"""

import sys
import argparse
import logging
from pathlib import Path

from config import (
    ensure_output_dirs, TRANSCRIPT_DIR, SLIDES_DIR, OUTPUT_DIR,
)
from utils.video_utils import check_ffmpeg

logger = logging.getLogger(__name__)


def main():
    """主流程入口。"""
    args = _parse_args()
    _setup_logging(args.debug)
    logger.info("=== 上交课堂视频提取器 ===")

    # 前置检查
    if not check_ffmpeg():
        sys.exit(1)
    ensure_output_dirs()

    # 步骤1：获取视频路径（下载或使用本地文件）
    teacher, screen = _resolve_videos(args)
    if not teacher and not screen:
        logger.error("没有可用的视频文件，退出")
        sys.exit(1)

    # 步骤2：语音转文字（断点续跑：已有 srt 就跳过）
    srt_path = _step_transcribe(teacher or screen, args)

    # 步骤3：PPT 页面提取（断点续跑：已有 slides 就跳过）
    slides_dir, timeline_path = _step_extract_slides(screen or teacher, args)

    # 步骤4：生成 PPTX
    _step_build_pptx(slides_dir, srt_path, timeline_path)

    logger.info("=== 全部完成 ===")


def _parse_args():
    """解析命令行参数。"""
    p = argparse.ArgumentParser(
        description="上交课堂视频提取器：下载视频 → 转文字 → 提取PPT → 生成PPTX"
    )
    p.add_argument("--url", help="课程视频页面 URL（触发下载）")
    p.add_argument("--teacher", help="教师视频路径（跳过下载）")
    p.add_argument("--screen", help="屏幕录制视频路径（跳过下载）")
    p.add_argument("--cookies", help="Cookie 文件路径（默认 config/cookies.txt）")
    p.add_argument("--model", help="Whisper 模型（large-v3/medium/small）")
    p.add_argument("--debug", action="store_true", help="输出调试信息")
    return p.parse_args()


def _setup_logging(debug=False):
    """配置日志格式。"""
    level = logging.DEBUG if debug else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )


def _resolve_videos(args):
    """
    获取 teacher 和 screen 视频路径。
    有 --url 就下载，有 --teacher/--screen 就直接用。

    返回: (teacher_path, screen_path)，可能一个为 None
    """
    teacher = args.teacher
    screen = args.screen

    if args.url:
        # 从 URL 下载
        from download import download_video
        videos = download_video(args.url, cookies_path=args.cookies)
        if not videos:
            logger.error("视频下载失败")
            return None, None

        # 简单策略：第一个文件当 teacher，第二个当 screen
        teacher = videos[0] if len(videos) >= 1 else None
        screen = videos[1] if len(videos) >= 2 else None
        if len(videos) == 1:
            logger.info("只有一个视频，将同时用于转录和 PPT 提取")
            screen = teacher

    # 验证文件存在
    if teacher and not Path(teacher).exists():
        logger.error(f"教师视频不存在: {teacher}")
        teacher = None
    if screen and not Path(screen).exists():
        logger.error(f"屏幕视频不存在: {screen}")
        screen = None

    return teacher, screen


def _step_transcribe(video_path, args):
    """
    步骤2：语音转文字。
    断点续跑：如果 transcript.srt 已存在则跳过。
    """
    srt_path = TRANSCRIPT_DIR / "transcript.srt"

    if srt_path.exists():
        logger.info(f"[跳过] 转录文件已存在: {srt_path}")
        return str(srt_path)

    if not video_path:
        logger.warning("没有可用于转录的视频")
        return None

    # 如果指定了模型，临时覆盖 config
    if args.model:
        import config
        config.WHISPER_MODEL = args.model
        logger.info(f"使用指定模型: {args.model}")

    logger.info(f"开始转录: {video_path}")
    from transcribe import transcribe_video
    _, srt = transcribe_video(video_path)
    return srt


def _step_extract_slides(video_path, args):
    """
    步骤3：PPT 页面提取。
    断点续跑：如果 slide_timeline.json 已存在则跳过。
    """
    timeline_path = SLIDES_DIR / "slide_timeline.json"

    if timeline_path.exists():
        logger.info(f"[跳过] 幻灯片已提取: {timeline_path}")
        return str(SLIDES_DIR), str(timeline_path)

    if not video_path:
        logger.warning("没有可用于 PPT 提取的视频")
        return None, None

    logger.info(f"开始 PPT 页面提取: {video_path}")
    from slide_extract import extract_slides
    return extract_slides(video_path)


def _step_build_pptx(slides_dir, srt_path, timeline_path):
    """
    步骤4：组装 PPTX。
    build_ppt.py 尚未实现时优雅跳过。
    """
    if not slides_dir or not timeline_path:
        logger.warning("缺少幻灯片数据，跳过 PPTX 生成")
        return

    pptx_path = OUTPUT_DIR / "lecture_slides.pptx"
    if pptx_path.exists():
        logger.info(f"[跳过] PPTX 已存在: {pptx_path}")
        return

    try:
        from build_ppt import build_pptx
        build_pptx(slides_dir, srt_path, timeline_path, str(pptx_path))
    except ImportError:
        logger.info("build_ppt.py 尚未实现，跳过 PPTX 生成")
    except Exception as e:
        logger.error(f"PPTX 生成失败: {e}")


if __name__ == "__main__":
    main()
