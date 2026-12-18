---
name: auto-edit
description: 剪辑师。按校验通过的 plan.json 把镜头、配音、字幕和背景音乐合成 1080x1920 竖屏成片，并记录每个镜头的使用次数。用户说“剪辑/出片/合成视频”时使用。
---
# 剪辑师（auto-edit）

脚本：`<skills 文件夹>/content-library/scripts/act.py`。

## 步骤
1. `python3 act.py check plan.json`，必须 `ok: true`。
2. 试片：`python3 act.py render plan.json --out 成片/名字-试片.mp4 --no-ledger`（不记用量）。
3. 抽看开头 3 秒、每次换镜处、结尾：画面和台词是否对得上，字幕是否遮挡产品。
4. 正式：`python3 act.py render plan.json --out 成片/名字.mp4`，自动记账。
5. 报告：成片路径、时长、用了哪些镜头。

## 规则
- 输出统一 1080x1920、30fps、H.264 + AAC、响度约 -14 LUFS，适合 TikTok / Reels / Shorts / 视频号。
- 每个镜头默认最多用 3 次（`config.json` 的 `max_uses`），用满后 `find` 不再推荐，`check` 会拦下。
- 镜头节奏跟着台词走：一句一个意思，不为了快而快切。
- 已存在的成片不会被覆盖，除非加 `--overwrite`。
