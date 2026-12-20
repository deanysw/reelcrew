---
name: shot-split
description: 旧名字，兼容保留。和 clipmind-ingest 是同一件事（拆镜头）。只在用户点名 shot-split 时使用；用户只是说要拆条、切镜头时，用 clipmind-ingest。
---
# 剪辑助理（shot-split，旧名字）

> 这个 Skill 只为兼容旧说法保留，以后会去掉。拆镜头现在由 ClipMind 的 `clipmind-ingest` 负责，两边用的是同一套程序和同一套选库规则，结果完全一样。

脚本：`<skills 文件夹>/content-library/scripts/act.py`（先按 content-library 完成 init）。

## 步骤
1. `python3 act.py scan`：列出还没拆过的新视频。
2. `python3 act.py split --all-new`（或 `split 子目录/文件.mp4` 只拆指定文件）。
3. 告诉用户每个文件切出几个镜头，然后交给场记（shot-tag）。

## 说明
- 单个原片默认不超过 3600 秒、最多 400 个镜头，可在 `.clipmind/config.json` 调整。
- 镜头太碎：`--threshold 0.45`；切得太少：`--threshold 0.2`。
- 已打过标的镜头重拆时不会被覆盖。出错的文件会单独列出，其他文件照常完成。
