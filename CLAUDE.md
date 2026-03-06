# CLAUDE.md — 上交课堂视频提取器

> 把这个文件放在项目根目录。Claude Code 每次启动自动读取。

---

## [项目专属区域]

### 项目名称
SJTU Lecture Extractor（上交课堂视频提取器）

### 一句话描述
从上交在线课程平台（oc.sjtu.edu.cn）下载课堂视频，自动提取语音转文字、识别PPT页面变化、选取最清晰帧，最终生成一份完整的 PPTX 文档（幻灯片图片为页面，语音转录为备注栏）——供学生复习使用。

### 技术栈
- **语言**：Python 3.11+
- **视频下载**：yt-dlp（优先）/ requests + ffmpeg（回退）
- **音频提取**：ffmpeg（提取为 16kHz 单声道 WAV）
- **语音识别**：faster-whisper（CTranslate2 加速版 Whisper，large-v3 模型，中文）
- **图像处理**：OpenCV（清晰度计算） + Pillow + imagehash（pHash 感知哈希）
- **PPT生成**：python-pptx
- **进度显示**：tqdm
- **部署方式**：本地命令行工具，不需要服务器

### 项目结构
```
sjtu-lecture-extractor/
├── CLAUDE.md              # 本文件 - Claude Code 持久化上下文
├── todo.md                # 里程碑跟踪
├── requirements.txt       # Python 依赖
├── config.py              # 全局配置（路径、阈值、模型参数）
├── main.py                # 主流程编排（一键运行四步管线）
├── download.py            # 步骤1：视频下载
├── transcribe.py          # 步骤2：语音转文字（输出 .txt + .srt）
├── slide_extract.py       # 步骤3：PPT页面识别与最清晰帧提取
├── build_ppt.py           # 步骤4：组装 PPTX（图片+备注）
├── utils/
│   ├── video_utils.py     # ffmpeg 封装（提取音频、批量截帧）
│   └── image_utils.py     # 图像对比（pHash、拉普拉斯清晰度、空白检测）
├── output/                # 所有输出（视频、音频、图片、PPTX）
└── config/
    └── cookies.txt        # 浏览器导出的登录 Cookie（Netscape 格式，gitignore）
```

### 当前阶段
项目初始化。详见 todo.md。

---

## 开发者背景

我不是专业开发者，使用 Claude Code 辅助编程。请：
- 代码加中文注释，关键逻辑额外解释
- 遇到复杂问题先给方案让我确认，不要直接大改
- 报错时解释原因 + 修复方案，不要只贴代码
- 优先最简实现，不要过度工程化

---

## 核心工作流（四步管线）

```
下载视频 → 提取音频/转文字 → 逐帧分析识别PPT页面 → 合成PPTX文档
```

### 步骤1 - download.py（视频下载）
- **输入**：课程视频页面 URL（如 `oc.sjtu.edu.cn/courses/87029/external_tools/9487`）+ cookies.txt
- 上交平台基于 Canvas LMS，视频可能托管在校内 CDN 或第三方播放器
- 优先用 yt-dlp + cookies 下载；如不支持，用 requests 从页面 HTML/JS 中正则提取 mp4/m3u8 链接后直接下载
- **输出**：teacher.mp4（教师画面）+ screen.mp4（PPT屏幕录制）
- ⚠️ 有些课程只有一个合并视频（画中画），需要能处理单视频情况
- ⚠️ 这是最可能需要反复调试的部分——视频 URL 的提取方式取决于平台具体实现

### 步骤2 - transcribe.py（语音转文字）
- **输入**：teacher.mp4（或任意含语音的视频）
- 用 ffmpeg 提取音频为 16kHz 单声道 WAV
- 用 faster-whisper（large-v3 模型，`language="zh"`）转录
- 启用 VAD（语音活动检测）过滤静音段
- **输出**：transcript.txt（带时间戳纯文本）+ transcript.srt（SRT 字幕格式）
- 如果机器没有 CUDA，自动回退到 CPU + int8 量化（会慢但能跑）

### 步骤3 - slide_extract.py（PPT页面识别，最复杂）
- **输入**：screen.mp4（PPT屏幕录制视频）
- 每 N 秒抽一帧（默认 2 秒，用 ffmpeg fps 滤镜批量抽取，不要逐帧调 ffmpeg）
- 用 **pHash（感知哈希）** 对比相邻帧，汉明距离 > 阈值（默认 10）→ 判定为换页
- **全局去重**：老师可能翻回旧页面，用全局哈希池记录所有已出现页面，重复的跳过
- 过滤过短段（< 3 秒）排除过渡帧
- 过滤空白帧（几乎全白或全黑的画面）
- 每个唯一页面，在其出现时间段内选取**最清晰的帧**（拉普拉斯方差 `cv2.Laplacian(gray, cv2.CV_64F).var()` 最高的）
- **输出**：slides/ 目录（slide_001.png, slide_002.png...）+ slide_timeline.json（每张幻灯片的起止时间）

### 步骤4 - build_ppt.py（生成PPTX）
- **输入**：slides/ 目录 + transcript.srt + slide_timeline.json
- 每张幻灯片图片作为一页 PPTX 的**全幅背景**（铺满整页）
- 根据时间轴匹配，将该时间段内的转录文字添加到**备注栏（speaker notes）**
- **输出**：lecture_slides.pptx

---

## 关键技术决策与参数

### pHash 感知哈希
- 库：`imagehash.phash(img, hash_size=16)`
- 汉明距离阈值（`PHASH_THRESHOLD`）：默认 **10**
  - 0-5 = 几乎相同页面（光线微变）
  - 6-12 = 灰色地带（需根据视频实测调参）
  - 13+ = 明确不同页面
- 建议：先用 `--debug` 模式输出所有相邻帧的哈希距离，画分布图后确定阈值

### 最清晰帧选择
- `cv2.Laplacian(gray, cv2.CV_64F).var()` — 值越高越清晰
- 在每个页面的时间段内均匀采样最多 10 帧，取最高分

### Whisper 模型选择
| 模型 | 大小 | 中文效果 | 速度 |
|------|------|----------|------|
| large-v3 | ~3GB | 最好 | GPU: 实时，CPU: 很慢 |
| medium | ~1.5GB | 好 | CPU 可接受 |
| small | ~500MB | 一般 | 快 |
- 首次运行会自动下载模型
- GPU 使用 float16，CPU 使用 int8 量化

### 上交平台视频特征
- URL 格式：`oc.sjtu.edu.cn/courses/{课程ID}/external_tools/{工具ID}`
- 课堂直播通常有两个视频流（教师 + PPT屏幕），可能同步也可能分开播放
- 需要登录态（Cookie），从浏览器用 "Get cookies.txt" 扩展导出
- 视频可能是 HLS (m3u8) 流，需要 ffmpeg 合并

---

## 常见问题应对

| 问题 | 原因 | 解决方案 |
|------|------|----------|
| 下载失败 | Cookie 过期 | 重新从浏览器导出 cookies.txt |
| yt-dlp 不识别 | 平台非标准播放器 | F12 Network 找 mp4/m3u8 URL，用 requests 下载 |
| 同一页被识别为多页 | 阈值太低 | 调大 `PHASH_THRESHOLD`（10→15） |
| 不同页被合并 | 阈值太高 | 调小 `PHASH_THRESHOLD`（10→7） |
| 转录质量差 | 模型太小/噪音大 | 用 large-v3 + 设 `language="zh"` |
| CUDA 不可用 | 没有 NVIDIA GPU | 自动回退 CPU，用 small/medium 模型 |

---

## 上下文管理规范（核心）

### 文件行数硬限制

| 文件类型 | 最大行数 | 超限动作 |
|----------|----------|----------|
| 单个源代码文件 | **200 行** | 立即拆分为多个文件 |
| 单个模块（目录内所有文件） | **2000 行** | 拆分为子模块 |
| 测试文件 | **300 行** | 按功能拆分测试文件 |
| 配置文件 | **100 行** | 拆分为多个配置文件 |

**每次创建或修改文件后，检查行数。接近限制时主动提醒我。**

### 编码规范
- 所有外部调用（API、文件IO、subprocess）必须 try-except
- 失败时 graceful degradation：友好提示 + 默认值，不崩溃
- 函数名用动词开头：`download_video()`, `extract_frames()`, `detect_slide_change()`
- 每个函数有 docstring + 中文注释
- 单个函数不超过 30 行（超过就拆）
- 敏感信息放 `.env` / `config/`，不硬编码
- 不要自行引入新依赖，需要新库时先问我

### 沟通关键词
| 我说 | 你做 |
|------|------|
| "清理一下" | 执行项目健康度检查（行数审计、死代码、TODO、描述同步） |
| "拆一下" | 检查指定文件行数，给出拆分方案 |
| "现在到哪了" | 总结当前进度，参考 todo.md |
| "省着点" | 减少 token：回复简短、不重复输出完整文件 |
| "全力跑" | 可以并行、大改、不用每步确认 |

### Git 规范
- commit 格式：`<类型>: <一句话描述>`（feat/fix/refactor/docs/chore）
- 绝不提交 .env、cookies.txt、output/、__pycache__/
