---
name: content-library
description: ReelCrew 主脚本 act.py 的所在位置（体检、制片 next、出片都靠它），其他 ReelCrew 岗位都依赖它。设素材库、找镜头、看用量这些日常素材操作，用 clipmind Skill；只在用户点名 content-library 或其他 ReelCrew 岗位让你来这里时使用。
---
# 素材管理（content-library）

> 日常素材操作（设库、找镜头、看用量）由 ClipMind 的 `clipmind` Skill 负责；这里保留 ReelCrew 自己的入口脚本 act.py。两边的选库规则是同一套（ClipMind 0.3.2 起）。

素材库由开源的 [ClipMind](https://github.com/deanysw/clipmind) 提供（`./install.sh` 会一起装好，另外还会装上 clipmind、clipmind-ingest、clipmind-tag、clipmind-match 四个 Skill，可以按脚本配镜头、列补拍清单、打包选中的镜头）。

所有命令都用同一个脚本：`<skills 文件夹>/content-library/scripts/act.py`（下文简写 `act.py`）。

**用户不用自己装任何东西。** 任何命令报「缺 FFmpeg」时，直接运行 `act.py setup` 自动安装（macOS 用 Homebrew，Windows 用 winget，Linux 用系统包管理器），装好再继续。Mac 没有 Homebrew 时，告诉用户在终端粘贴 brew.sh 首页那一行。

## 第一次使用
0. `python3 act.py setup`：自动装好 FFmpeg（已装会直接跳过）。
1. `python3 act.py init "<素材文件夹>"`：可以是本机文件夹、移动硬盘、NAS 或网盘同步目录。
2. 打开 `<素材文件夹>/.clipmind/products.md`，每个产品写一个 `## 产品名` 和识别特征。
3. `python3 act.py doctor`：`ok: true` 就可以开工。

## 常用命令
- `act.py doctor`：环境、产品、镜头数、密钥、是否有人正在写。
- `act.py next`：看现在到哪一步、下一步做什么（制片 producer 用它带新手）。
- `act.py find "关键词" [--product 名] [--usage hook|pain|demo|proof|scene|cta]`：找可用镜头，默认只返回「可直接使用」且没用满的。
- `act.py show <镜头id>`：镜头详情、原片位置、预览图。
- `act.py board`：打开看板，让用户在浏览器里自己翻镜头、挑镜头。返回的 `say` 可以直接转述；打不开时请用户在自己的终端运行 `act.py board --foreground`。
- `act.py usage`：多少镜头还没用过、多少已用满。

## 规则
- 原片只读：脚本不会改动、移动或复制原视频，所有数据在 `.clipmind/` 里（老素材库的 `.reelcrew/` 照常能用，不用迁移）。
- 同一时间只允许一人写入（`write.lock`）。提示有锁时先等，确认无人使用再删锁文件夹。
- 换电脑或换人：只要指向同一个素材文件夹，看到的就是同一份标签和用量。
- 用哪个库：本次 `--library` > 环境变量 `CLIPMIND_LIBRARY`（旧的 `REELCREW_LIBRARY` 也认）> 当前文件夹所在的库 > 最近用过的库。返回 `library_conflict` 或 `pick_library` 时先问用户，不要自己加 `--confirm-library`。
