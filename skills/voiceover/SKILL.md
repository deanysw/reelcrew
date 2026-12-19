---
name: voiceover
description: 配音师。把一行一句的脚本逐句生成配音和时长清单，供剪辑使用。推荐 ElevenLabs，也支持免费的系统语音，或导入任何其他配音工具和真人录音。用户说“配音/生成口播/导入录音”时使用。
---
# 配音师（voiceover）

脚本：`<skills 文件夹>/voiceover/scripts/voice.py`。缺 FFmpeg 先运行 `content-library/scripts/act.py setup` 自动安装。

## 选哪种配音
| 方式 | 适合 | 命令 |
|---|---|---|
| **ElevenLabs（推荐）** | 正式发布，声音最自然，按字符付费 | `make --provider elevenlabs --voice <id>` |
| 系统语音 | 免费离线，先听节奏、打草稿（Mac 自带） | `make --provider system` |
| 导入 | 用剪映、豆包、Azure 等别的工具，或真人录音 | `import script.txt <音频文件夹>` |
| 试跑 | 不出声，只为先剪出节奏 | `make --dry-run` |

用户没说用哪种时：推荐 ElevenLabs；还没有账号就先用系统语音或试跑把片子剪出来。

## ElevenLabs 第一次使用
- `python3 voice.py set-key`：在终端里粘贴 API Key（不显示、只存本机、权限 600）。也可以用环境变量 `ELEVENLABS_API_KEY`。
- **绝不要把 Key 发在聊天里或写进文件**。用户在聊天里贴了 Key，提醒对方去后台作废重建。
- `python3 voice.py voices` 列出声音；`python3 voice.py balance` 查剩余额度和重置日期（返回里的 say 可直接转述）。每次查询和每次正式配音后，余额都会存到 `~/.config/reelcrew/voice-status.json`，制片（act.py next）发现少于 2000 字符会提醒。

## 步骤
1. 脚本 `.txt` 一行一句，`#` 开头的行跳过。一句别太长（一般 ≤ 20 个英文词或 30 个汉字）。
2. 生成：`python3 voice.py make script.txt --voice <voice_id>`（可加 `--model`，默认 eleven_multilingual_v2）。
   导入：音频一句一个文件，按文件名排好序（如 01.mp3、02.mp3），`python3 voice.py import script.txt 录音文件夹/`，核对返回的「文件 ↔ 句子」对应关系。
3. 输出文件夹里有 `line-01.mp3 …` 和 `manifest.json`，交给分镜师 / 剪辑师。

## 规则
- 同一句、同一声音、同一模型生成过就复用，不重复扣费；改了哪句只重做哪句。
- 超时或断网不自动重试（防重复扣费），原命令再跑一次即可续做。
- 单次超过 `--max-chars`（默认 3000 字符）会停下，确认后再调大。

## 缺 Key 时
脚本发现没有 Key 会主动处理：在终端里直接运行，它会当场问你要不要粘贴（不显示、存本机、权限 600）；由 AI 助手调用时，它返回 `"need_key"`（退出码 5），里面有 `ask_user` / `if_yes` / `if_no`。
助手看到 `need_key` 时：用大白话问用户有没有 Key；有，就请用户在自己的终端运行 `if_yes` 里的命令；没有，就把 `if_no` 里的替代方案列给用户选。**绝不要让用户把 Key 贴进聊天。**
