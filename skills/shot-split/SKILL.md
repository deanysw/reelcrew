---
name: shot-split
description: 拆条师。把素材文件夹里的新原片按画面变化自动切成镜头，并为每个镜头生成三帧预览图，等待打标。用户说“拆条/切镜头/处理新素材”时使用。
---
# 拆条师（shot-split）

脚本：`<skills 文件夹>/content-library/scripts/act.py`（先按 content-library 完成 init）。

## 步骤
1. `python3 act.py scan`：列出还没拆过的新视频。
2. `python3 act.py split --all-new`（或 `split 子目录/文件.mp4` 只拆指定文件）。
3. 告诉用户每个文件切出几个镜头，然后交给打标员（shot-tag）。

## 说明
- 单个原片默认不超过 600 秒、最多 60 个镜头，可在 `.ai-content-team/config.json` 调整。
- 镜头太碎：`--threshold 0.45`；切得太少：`--threshold 0.2`。
- 已打过标的镜头重拆时不会被覆盖。出错的文件会单独列出，其他文件照常完成。
