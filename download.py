"""
download.py — 视频下载（步骤1）
优先使用 yt-dlp + cookies 下载；失败则回退到 requests + 正则提取。
"""

import re
import logging
import subprocess
from pathlib import Path

from config import COOKIES_FILE, VIDEO_DIR, DOWNLOAD_TIMEOUT, DOWNLOAD_RETRIES

logger = logging.getLogger(__name__)


def download_video(url, cookies_path=None, output_dir=None):
    """主入口：下载课程视频。优先 yt-dlp，失败回退 requests。"""
    cookies = Path(cookies_path or COOKIES_FILE)
    out_dir = Path(output_dir or VIDEO_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)

    if not cookies.exists():
        logger.error(f"Cookie 文件不存在: {cookies}")
        logger.error("请用浏览器扩展 'Get cookies.txt' 导出到 config/cookies.txt")
        return []

    # 方案一：yt-dlp
    logger.info("尝试 yt-dlp 下载...")
    videos = _download_with_ytdlp(url, str(cookies), out_dir)
    if videos:
        return videos

    # 方案二：requests 回退
    logger.info("yt-dlp 失败，尝试 requests 回退...")
    return _download_with_requests(url, str(cookies), out_dir)


def _download_with_ytdlp(url, cookies_path, output_dir):
    """用 yt-dlp 下载视频，返回文件路径列表。"""
    try:
        template = str(output_dir / "%(title)s.%(ext)s")
        cmd = [
            "yt-dlp",
            "--cookies", cookies_path,
            "-o", template,
            "--no-check-certificates",
            "--retries", str(DOWNLOAD_RETRIES),
            url
        ]
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=1800
        )
        if result.returncode != 0:
            logger.warning(f"yt-dlp 返回错误: {result.stderr[-300:]}")
            return []

        # 收集下载的视频文件
        videos = _find_video_files(output_dir)
        logger.info(f"yt-dlp 下载完成: {[v.name for v in videos]}")
        return [str(v) for v in videos]
    except FileNotFoundError:
        logger.warning("yt-dlp 未安装，请: pip install yt-dlp")
        return []
    except subprocess.TimeoutExpired:
        logger.warning("yt-dlp 下载超时（30分钟）")
        return []


def _download_with_requests(url, cookies_path, output_dir):
    """回退方案：解析页面 HTML，正则提取视频链接并下载。"""
    cookie_dict = _parse_cookies_file(cookies_path)
    if not cookie_dict:
        return []

    video_urls = _extract_video_urls(url, cookie_dict)
    if not video_urls:
        logger.error("未找到视频链接，请手动 F12 抓取 mp4/m3u8 地址")
        return []

    # 逐个下载找到的视频
    downloaded = []
    for i, vurl in enumerate(video_urls):
        name = f"video_{i + 1}.mp4"
        dest = output_dir / name
        if _download_single_file(vurl, dest, cookie_dict):
            downloaded.append(str(dest))
    return downloaded


def _parse_cookies_file(cookies_path):
    """解析 Netscape 格式 cookies.txt → 字典。"""
    cookies = {}
    try:
        with open(cookies_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                parts = line.split("\t")
                if len(parts) >= 7:
                    # 格式: domain flag path secure expiry name value
                    cookies[parts[5]] = parts[6]
        return cookies
    except Exception as e:
        logger.error(f"解析 Cookie 文件失败: {e}")
        return {}


def _extract_video_urls(page_url, cookie_dict):
    """从页面 HTML 中正则提取 mp4/m3u8 视频链接。"""
    try:
        import requests
        resp = requests.get(
            page_url, cookies=cookie_dict,
            timeout=DOWNLOAD_TIMEOUT, verify=False
        )
        resp.raise_for_status()
    except Exception as e:
        logger.error(f"获取页面失败: {e}")
        return []

    # 正则匹配 mp4 和 m3u8 链接
    patterns = [r'https?://[^\s"\'<>]+\.mp4[^\s"\'<>]*',
                r'https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*']
    urls = []
    for pat in patterns:
        urls.extend(re.findall(pat, resp.text))
    # 去重并保持顺序
    seen = set()
    unique = [u for u in urls if u not in seen and not seen.add(u)]
    logger.info(f"从页面提取到 {len(unique)} 个视频链接")
    return unique


def _download_single_file(url, output_path, cookie_dict):
    """下载单个文件。mp4 用 requests，m3u8 用 ffmpeg。"""
    if ".m3u8" in url:
        return _download_m3u8_with_ffmpeg(url, output_path)
    return _download_mp4_with_requests(url, output_path, cookie_dict)


def _download_mp4_with_requests(url, output_path, cookie_dict):
    """用 requests 流式下载 mp4 文件（支持进度条）。"""
    try:
        import requests
        from tqdm import tqdm
        logger.info(f"下载: {url[:80]}...")
        resp = requests.get(
            url, cookies=cookie_dict, stream=True,
            timeout=DOWNLOAD_TIMEOUT, verify=False
        )
        resp.raise_for_status()
        total = int(resp.headers.get("content-length", 0))
        with open(output_path, "wb") as f:
            with tqdm(total=total, unit="B", unit_scale=True) as pbar:
                for chunk in resp.iter_content(chunk_size=8192):
                    f.write(chunk)
                    pbar.update(len(chunk))
        logger.info(f"已保存: {output_path}")
        return True
    except Exception as e:
        logger.error(f"下载失败: {e}")
        return False


def _download_m3u8_with_ffmpeg(url, output_path):
    """用 ffmpeg 下载 HLS (m3u8) 流并合并为 mp4。"""
    try:
        cmd = [
            "ffmpeg", "-y",
            "-i", url,
            "-c", "copy",          # 直接复制流，不重编码
            str(output_path)
        ]
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=3600
        )
        if result.returncode != 0:
            logger.error(f"m3u8 下载失败: {result.stderr[-300:]}")
            return False
        logger.info(f"HLS 流已合并: {output_path}")
        return True
    except (FileNotFoundError, subprocess.TimeoutExpired) as e:
        logger.error(f"ffmpeg 下载 m3u8 失败: {e}")
        return False


def _find_video_files(directory):
    """在目录中查找所有视频文件。"""
    exts = ("*.mp4", "*.mkv", "*.webm", "*.flv")
    files = []
    for ext in exts:
        files.extend(Path(directory).glob(ext))
    return sorted(files)
