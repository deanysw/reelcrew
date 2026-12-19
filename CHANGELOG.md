# 更新记录

每次发版：改 `skills/content-library/scripts/act.py` 的 VERSION，在这里最上面加一节。合并到 main 后会自动发布 GitHub Release。

## 0.2.1 · 2026-12-19

一个人，就是一支短视频团队。这一版把素材库交给 [ClipMind](https://github.com/deanysw/ClipMind)，并修好了真机（Mac）测试中发现的问题。

### 新变化
- **素材库改用 ClipMind**：拆镜头、打标签、分类存放、找素材都由 ClipMind 负责；`install.sh` 自动下载 ClipMind。
- **没有 Homebrew 也能装**：自动下载免安装版 FFmpeg，不需要管理员权限。
- **中文字幕**：自动挑选系统里的中文字体，长句在停顿处换行，不再显示成方块，也不会在词中间断开。
- **缺镜头先出字卡**：分镜里写 `missing`，成片会先用字卡占位，并生成补拍清单。
- **只用镜头里的一段**：分镜可写入出点 `{"id", "in", "out"}`。
- **试配不会覆盖付费配音**：`--dry-run` 放在单独的「-试配」文件夹；付费配音按电脑缓存，换素材库也不会重复扣费。
- **制片（next）会先提醒**：缺镜头、AI 画面和实拍混用、配音余额低、上次出片没登记、镜头太短会定格，都会先告诉你；出过试片后直接带你出正式版。
- **出错说人话**：每个错误都分三段，说清发生了什么、怎么修、需要问你什么。
- **AI 自动上手**：建素材库时会放一份 AGENTS.md / CLAUDE.md，任何 AI 打开文件夹都会先看「下一步」。
- **配音余额**：`voice.py balance` 会显示剩余字符和重置日期。

### 安装
```bash
git clone https://github.com/deanysw/reelcrew.git && cd reelcrew && ./install.sh
```

需要 ClipMind 0.3.1 或更新版本（install.sh 会自动处理）。

## 0.1.0 · 2026-12-18

- 第一版：剪辑助理、场记、编导、配音师、分镜师、AI 摄影师、剪辑师七个岗位，一个素材文件夹跑完从原片到成片
