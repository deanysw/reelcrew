---
name: auto-edit
description: 剪辑师。按校验通过的 plan.json 把镜头、配音、背景音乐（用户要的话加字幕）合成短视频成片（画幅可选：9:16 / 3:4 / 4:5 / 1:1 / 16:9），并记录每个镜头的使用次数。用户说“剪辑/出片/合成视频”时使用。
---
# 剪辑师（auto-edit）

脚本：`<skills 文件夹>/content-library/scripts/act.py`。

## 步骤
1. `python3 act.py check plan.json`，必须 `ok: true`。
2. 先问用户发哪个平台，定画幅。试片：`python3 act.py render plan.json --out 成片/名字-试片.mp4 --no-ledger`（不记用量）。
3. 抽看开头 3 秒、每次换镜处、结尾：画面和台词是否对得上；开了字幕的话，字幕是否遮挡产品；有开头大字的，大字是否挡住产品（挡了就改 `hook_title.position`）；有放大（punch / push）的镜头，产品是否被裁出画面（被裁就给这个镜头写 `crop` 指向产品）。用了模板的，模板说明见 `templates/README.md`。
4. 用户看过试片说可以：`python3 act.py approve plan.json`（确认只对这一版有效）。
5. 正式：`python3 act.py render plan.json --out 成片/名字.mp4`，自动记账。试片之后计划改过、试片被删或被换，会拒绝出正式版、不记账，先出新试片。
6. 报告：成片路径、时长、用了哪些镜头。每次出片都会自动留一份成片档案（结果里的 `archive`），不用另外操作。结果里 `missing_lines` 不为 0 时，这是带字卡的样片：把 `shoot_list`（补拍清单）交给用户，补拍入库后改 plan 再出正式版。

## 规则
- 画幅按发布平台选：TikTok / 抖音 / Reels / Shorts / 视频号用 `9:16`（默认），小红书用 `3:4`，Instagram 信息流 `4:5`，方形 `1:1`，B 站 / YouTube 横屏 `16:9`。写在 plan.json 的 `format`，或命令行 `--format 3:4`。同一份计划换画幅就能出多平台版本。
- 默认 30fps（`fps` / `--fps` 可改）、H.264 + AAC、响度约 -14 LUFS。原片自动居中裁切填满画面，拍摄时把主体放在画面中间更安全。
- 每个镜头默认最多用 3 次（`config.json` 的 `max_uses`），用满后 `find` 不再推荐，`check` 会拦下。
- 镜头节奏跟着台词走：一句一个意思，不为了快而快切。
- plan 里有 `missing` 的句子会出深色字卡占位，不记用量、不算成片。
- 已存在的成片不会被覆盖，除非加 `--overwrite`（它不算确认）。没出过试片的计划可以直接出正式版；出过试片又要跳过确认，只有用户明确说时才加 `--no-trial`。
- `check` / `render` 逐句核对台词、配音记录、稿子和音频文件，对不上会在 `mismatches` 里指出第几句。
- 用户问「这条片子当时用的哪版稿子、哪些镜头」：`python3 act.py trace <成片文件或 sha256>`（只读）。档案和时间线格式见 `references/timeline-format.md`。`level` 是 `unknown` 时，照实告诉用户这个文件对不上任何档案（可能出片后又被别的软件改过），不要拿现在的计划去猜。
