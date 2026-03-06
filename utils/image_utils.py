"""
image_utils.py — 图像对比工具
提供 pHash 感知哈希、拉普拉斯清晰度评分、空白帧检测等功能。
"""

from __future__ import annotations

import logging
import numpy as np
from PIL import Image

logger = logging.getLogger(__name__)


def compute_phash(image_path: str, hash_size: int = 16):
    """
    计算图片的感知哈希（pHash）。

    参数:
        image_path: 图片路径
        hash_size:  哈希尺寸（默认 16，即 16x16 = 256 位）
    返回:
        imagehash.ImageHash 对象，失败返回 None
    """
    try:
        import imagehash
        img = Image.open(image_path)
        return imagehash.phash(img, hash_size=hash_size)
    except Exception as e:
        logger.error(f"计算 pHash 失败: {image_path}, 错误: {e}")
        return None


def compute_hamming_distance(hash1, hash2) -> int:
    """
    计算两个 pHash 之间的汉明距离。
    距离越大 = 差异越大。

    参数:
        hash1, hash2: imagehash.ImageHash 对象
    返回:
        汉明距离（整数），任一为 None 时返回 -1
    """
    if hash1 is None or hash2 is None:
        return -1
    return hash1 - hash2  # imagehash 重载了减法运算符


def compute_sharpness(image_path: str) -> float:
    """
    计算图片清晰度（拉普拉斯方差法）。
    值越高 = 越清晰（边缘越多/越锐利）。

    原理: 拉普拉斯算子检测边缘，方差衡量边缘的丰富程度。
    模糊图片的边缘少，方差低；清晰图片反之。

    参数:
        image_path: 图片路径
    返回:
        清晰度分数（float），失败返回 0.0
    """
    try:
        import cv2
        # 读取图片并转灰度
        img = cv2.imread(str(image_path))
        if img is None:
            logger.error(f"无法读取图片: {image_path}")
            return 0.0
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        # 拉普拉斯方差 = 清晰度指标
        laplacian_var = cv2.Laplacian(gray, cv2.CV_64F).var()
        return float(laplacian_var)
    except Exception as e:
        logger.error(f"计算清晰度失败: {image_path}, 错误: {e}")
        return 0.0


def is_blank_frame(image_path: str,
                   white_thresh: int = 240,
                   black_thresh: int = 15,
                   std_thresh: int = 10) -> bool:
    """
    检测是否为空白帧（全白、全黑或纯色）。

    判定逻辑:
    1. 灰度均值 > white_thresh → 全白
    2. 灰度均值 < black_thresh → 全黑
    3. 灰度标准差 < std_thresh → 纯色（没有内容）

    参数:
        image_path:    图片路径
        white_thresh:  全白阈值（默认 240）
        black_thresh:  全黑阈值（默认 15）
        std_thresh:    纯色判定的标准差阈值（默认 10）
    返回:
        True = 空白帧，应跳过
    """
    try:
        import cv2
        img = cv2.imread(str(image_path))
        if img is None:
            return True  # 读不了的图当空白处理
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        mean_val = np.mean(gray)
        std_val = np.std(gray)

        if mean_val > white_thresh:
            logger.debug(f"空白帧(全白): {image_path}, 均值={mean_val:.1f}")
            return True
        if mean_val < black_thresh:
            logger.debug(f"空白帧(全黑): {image_path}, 均值={mean_val:.1f}")
            return True
        if std_val < std_thresh:
            logger.debug(f"空白帧(纯色): {image_path}, 标准差={std_val:.1f}")
            return True
        return False
    except Exception as e:
        logger.error(f"空白检测失败: {image_path}, 错误: {e}")
        return True  # 出错时保守处理，跳过该帧


def select_sharpest_frame(frame_paths: list[str]) -> str | None:
    """
    从一组帧中选出最清晰的那张。

    参数:
        frame_paths: 候选帧路径列表
    返回:
        最清晰帧的路径，列表为空返回 None
    """
    if not frame_paths:
        return None

    best_path = None
    best_score = -1.0

    for path in frame_paths:
        score = compute_sharpness(path)
        if score > best_score:
            best_score = score
            best_path = path

    logger.debug(f"最清晰帧: {best_path} (分数={best_score:.1f})")
    return best_path


def is_duplicate_slide(new_hash, existing_hashes: list,
                       threshold: int = 8) -> bool:
    """
    检查新页面是否与已有页面重复（全局去重）。
    用于处理老师翻回旧页面的情况。

    参数:
        new_hash:        新帧的 pHash
        existing_hashes: 已记录的所有唯一页面 pHash 列表
        threshold:       去重汉明距离阈值（比换页阈值更严格）
    返回:
        True = 重复页面，应跳过
    """
    if new_hash is None:
        return False
    for existing in existing_hashes:
        dist = compute_hamming_distance(new_hash, existing)
        if 0 <= dist <= threshold:
            return True
    return False
