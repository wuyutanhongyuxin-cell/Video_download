# SJTU Lecture Extractor

> 上海交通大学在线课堂视频 → 一键生成 PPT 复习文档

从 [上交在线课程平台](https://oc.sjtu.edu.cn)（Canvas LMS）下载课堂录像，自动完成 **语音转文字 + PPT 页面识别 + PPTX 生成**，最终输出一份带备注的幻灯片文档，方便课后复习。

---

## 效果展示

```
课堂视频 → 🎯 自动提取 → 完整 PPTX 文档
                          ├── 每页 = 老师的一张 PPT（最清晰的那帧）
                          └── 备注栏 = 该页对应时间段的课堂转录文字
```

## 四步管线

```
┌──────────┐    ┌───────────┐    ┌─────────────┐    ┌──────────┐
│ 1. 下载  │───▶│ 2. 转文字 │───▶│ 3. 提取PPT  │───▶│ 4. 生成  │
│  视频    │    │ (Whisper) │    │ (pHash去重) │    │  PPTX   │
└──────────┘    └───────────┘    └─────────────┘    └──────────┘
```

| 步骤 | 文件 | 说明 |
|------|------|------|
| 1 | `download.py` | yt-dlp 优先，失败回退 requests + 正则提取 mp4/m3u8 |
| 2 | `transcribe.py` | ffmpeg 提取音频 → faster-whisper 中文转录 → .txt + .srt |
| 3 | `slide_extract.py` | 批量抽帧 → pHash 换页检测 → 全局去重 → 拉普拉斯方差选最清晰帧 |
| 4 | `build_ppt.py` | 图片铺满每页 + 按时间轴匹配转录文字写入备注栏 |

---

## 快速开始

### 1. 环境要求

- **Python** 3.9+
- **ffmpeg**（必须，[下载地址](https://ffmpeg.org/download.html)，确保加入 PATH）
- **GPU**（可选，有 NVIDIA GPU + CUDA 会快很多，没有也能跑）

### 2. 安装依赖

```bash
git clone https://github.com/wuyutanhongyuxin-cell/Video_download.git
cd Video_download

# 创建虚拟环境（推荐）
python -m venv .venv

# 激活虚拟环境
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

# 安装 Python 依赖
pip install -r requirements.txt
```

### 3. 准备 Cookie（下载视频需要）

上交平台需要登录才能访问视频，需要从浏览器导出 Cookie：

1. 安装浏览器扩展 [Get cookies.txt LOCALLY](https://chromewebstore.google.com/detail/get-cookiestxt-locally/cclelndahbckbenkjhflpdbgdldlbecc)
2. 登录 [oc.sjtu.edu.cn](https://oc.sjtu.edu.cn)
3. 点击扩展图标 → 导出为 `cookies.txt`
4. 将文件放到项目目录：`config/cookies.txt`

### 4. 运行

```bash
# 方式一：从 URL 一键全流程（下载 + 转录 + 提取 + 生成）
python main.py --url "https://oc.sjtu.edu.cn/courses/12345/external_tools/6789"

# 方式二：已有视频文件，跳过下载
python main.py --teacher teacher.mp4 --screen screen.mp4

# 方式三：只有一个视频（画中画模式）
python main.py --teacher lecture.mp4 --screen lecture.mp4

# 使用小模型（CPU 友好，速度更快）
python main.py --teacher teacher.mp4 --screen screen.mp4 --model small

# 调试模式（输出详细日志，便于调参）
python main.py --teacher teacher.mp4 --screen screen.mp4 --debug
```

### 5. 输出文件

运行完成后，所有输出在 `output/` 目录：

```
output/
├── videos/              # 下载的视频
├── audio/audio.wav      # 提取的音频
├── transcripts/
│   ├── transcript.txt   # 带时间戳的文字转录
│   └── transcript.srt   # SRT 字幕文件
├── frames/              # 抽取的原始帧（可删除）
├── slides/
│   ├── slide_001.png    # 识别出的 PPT 页面（最清晰帧）
│   ├── slide_002.png
│   ├── ...
│   └── slide_timeline.json  # 每页的起止时间
└── lecture_slides.pptx  # 最终成果！
```

---

## 核心算法

### PPT 页面识别（slide_extract.py）

这是最复杂也是最核心的步骤：

```
                    ┌─────────────────────────────────────────────┐
 screen.mp4 ──────▶│  每2秒抽一帧（ffmpeg fps 滤镜批量抽取）      │
                    └──────────────┬──────────────────────────────┘
                                   ▼
                    ┌─────────────────────────────────────────────┐
                    │  过滤空白帧（全白/全黑/纯色检测）             │
                    └──────────────┬──────────────────────────────┘
                                   ▼
                    ┌─────────────────────────────────────────────┐
                    │  pHash 感知哈希对比相邻帧                    │
                    │  汉明距离 > 10 → 判定换页                    │
                    └──────────────┬──────────────────────────────┘
                                   ▼
                    ┌─────────────────────────────────────────────┐
                    │  过滤过短段（< 3秒 = 过渡帧）                │
                    └──────────────┬──────────────────────────────┘
                                   ▼
                    ┌─────────────────────────────────────────────┐
                    │  全局去重（老师翻回旧页面时跳过）             │
                    └──────────────┬──────────────────────────────┘
                                   ▼
                    ┌─────────────────────────────────────────────┐
                    │  每个页面采样最多10帧                         │
                    │  拉普拉斯方差选出最清晰的一帧                 │
                    └──────────────┬──────────────────────────────┘
                                   ▼
                          slide_001.png ...
                       + slide_timeline.json
```

### 断点续跑

程序会自动检测已有输出，跳过已完成的步骤：
- `transcript.srt` 存在 → 跳过转录
- `slide_timeline.json` 存在 → 跳过 PPT 提取
- `lecture_slides.pptx` 存在 → 跳过 PPTX 生成

想要重新运行某个步骤？删除对应的输出文件即可。

---

## 调参指南

如果 PPT 识别效果不理想，可以修改 `config.py` 中的参数：

| 参数 | 默认值 | 调整场景 |
|------|--------|----------|
| `PHASH_THRESHOLD` | 10 | 同一页被识别为多页 → 调大（如 15）；不同页被合并 → 调小（如 7） |
| `DEDUP_THRESHOLD` | 8 | 全局去重的严格程度，值越大越宽松 |
| `FRAME_INTERVAL` | 2 | 抽帧间隔（秒），值越小精度越高但处理越慢 |
| `MIN_SLIDE_DURATION` | 3 | 过滤过短段的阈值（秒） |
| `WHISPER_MODEL` | large-v3 | CPU 太慢可换 `medium` 或 `small` |

> 建议先用 `--debug` 模式运行，观察日志中输出的汉明距离分布来确定最佳 `PHASH_THRESHOLD`。

---

## 项目结构

```
├── main.py              # 主流程编排（一键运行四步管线）
├── download.py          # 步骤1：视频下载
├── transcribe.py        # 步骤2：语音转文字
├── slide_extract.py     # 步骤3：PPT 页面识别
├── build_ppt.py         # 步骤4：组装 PPTX
├── config.py            # 全局配置（路径、阈值、模型参数）
├── requirements.txt     # Python 依赖
├── utils/
│   ├── video_utils.py   # ffmpeg 封装（提取音频、批量截帧）
│   └── image_utils.py   # 图像工具（pHash、清晰度、空白检测）
├── config/
│   └── cookies.txt      # 浏览器导出的登录 Cookie（不入库）
└── output/              # 所有输出文件（不入库）
```

## 常见问题

| 问题 | 解决方案 |
|------|----------|
| 下载失败 | Cookie 可能过期，重新从浏览器导出 `cookies.txt` |
| yt-dlp 不识别 | 上交平台播放器非标准，用 F12 Network 找到 mp4/m3u8 地址后手动下载 |
| 转录很慢 | 换小模型：`--model small`，或确认 GPU 可用 |
| CUDA 不可用 | 程序会自动回退 CPU + int8 量化，可正常运行 |
| ffmpeg 未找到 | 安装 ffmpeg 并确保在系统 PATH 中 |

## License

MIT
