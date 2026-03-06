# 里程碑跟踪 — SJTU Lecture Extractor

## 阶段一：项目骨架 ✅
- [x] 创建 CLAUDE.md（项目上下文）
- [x] 创建 config.py（全局配置）
- [x] 创建 requirements.txt（依赖清单）
- [x] 创建 utils/video_utils.py（ffmpeg 封装）
- [x] 创建 utils/image_utils.py（图像对比工具）
- [x] 创建 todo.md（本文件）

## 阶段二：四步管线实现
- [x] download.py — 视频下载（yt-dlp + requests 回退）
- [x] transcribe.py — 语音转文字（faster-whisper）
- [x] slide_extract.py — PPT 页面识别与最清晰帧选取
- [x] build_ppt.py — 组装 PPTX（图片 + 备注）
- [x] main.py — 主流程编排（串联四步 + 断点续跑）

## 阶段三：测试与调优
- [ ] 用真实课程视频端到端测试
- [ ] 调整 pHash 阈值（分析汉明距离分布）
- [ ] 调整 Whisper 模型（速度 vs 质量权衡）
- [ ] 处理边界情况（单视频、无 PPT、网络中断）

## 阶段四：易用性
- [x] 命令行参数支持（argparse，已集成到 main.py）
- [x] 错误提示优化（友好的中文报错）
- [x] .gitignore 配置
- [ ] 使用说明文档
