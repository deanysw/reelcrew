---
name: voiceover
description: 配音员。把一行一句的英文或中文脚本用 ElevenLabs 生成逐句配音和时长清单，供剪辑使用；支持不扣费试跑。用户说“配音/生成口播”时使用。
---
# 配音员（voiceover）

脚本：`<skills 文件夹>/voiceover/scripts/voice.py`。

## 第一次使用
- `python3 voice.py set-key`：在终端里粘贴 ElevenLabs API Key（不显示、只存本机、权限 600）。也可以用环境变量 `ELEVENLABS_API_KEY`。
- **绝不要把 Key 发在聊天里或写进文件**。用户在聊天里贴了 Key，提醒对方去后台作废重建。
- `python3 voice.py voices`：列出可用声音；`python3 voice.py balance`：剩余额度。

## 步骤
1. 脚本 `.txt` 一行一句，`#` 开头的行跳过。一句别太长（一般 ≤ 20 个英文词）。
2. 先试跑：`python3 voice.py make script.txt --voice <voice_id> --dry-run`，生成静音占位，可以直接拿去剪辑看节奏，不扣费。
3. 正式：`python3 voice.py make script.txt --voice <voice_id> [--model eleven_multilingual_v2]`。
4. 输出文件夹里有 `line-01.mp3 …` 和 `manifest.json`，把文件夹交给选镜师/剪辑师。

## 规则
- 同一句、同一声音、同一模型已经生成过就直接复用，不重复扣费；改了哪句只重做哪句。
- 超时或断网不会自动重试（防止重复扣费），原命令再跑一次即可续做。
- 单次超过 `--max-chars`（默认 3000 字符）会停下，确认后再调大。
