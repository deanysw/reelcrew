---
name: voiceover
description: 配音师。把一行一句的脚本逐句生成配音和时长清单，供剪辑使用。默认用免费、自然的 Kokoro AI 声音（不用密钥），有 ElevenLabs 账号可以用 ElevenLabs，也能导入任何其他配音工具和真人录音。用户说“配音/生成口播/导入录音”时使用。
---
# 配音师（voiceover）

脚本：`<skills 文件夹>/voiceover/scripts/voice.py`。缺 FFmpeg 先运行 `content-library/scripts/act.py setup` 自动安装。

## 选哪种配音
| 方式 | 适合 | 命令 |
|---|---|---|
| **Kokoro（默认，免费）** | 不用密钥、不花钱、离线，英文接近真人。第一次自动下载约 350 MB | `make script.txt --voice heart` |
| ElevenLabs | 声音最自然，按字符付费，要 API Key | `make --provider elevenlabs --voice <id>` |
| 导入 | 用剪映、豆包、Azure 等别的工具，或真人录音 | `import script.txt <音频文件夹>` |
| 系统语音 | 比较机械，只在 Kokoro 装不上时兜底 | `make --provider system` |
| 试跑 | 不出声，只为先剪出节奏 | `make --dry-run` |

不加 `--provider` 时：用户有 ElevenLabs Key 并且指定了 ElevenLabs 的 voice_id 就用 ElevenLabs，其他情况都用 Kokoro。Kokoro 装不上（没有 Python 3.10–3.13、断网）会自动退回系统声音，返回里的 `fallback` 说明原因，要转告用户。

## 免费声音怎么挑
第一次配音前先让用户试听、自己挑：
1. `python3 voice.py samples --out 声音试听`：每个声音生成一段试听（可加 `--text "用户自己的一句台词"`）。把文件交给用户听。
2. `python3 voice.py voices --provider kokoro`：列出声音和介绍。

| 名字 | 听起来 |
|---|---|
| heart（默认） | 女声，温暖自然，像朋友在推荐 |
| bella | 女声，明亮有活力 |
| nicole | 女声，轻声细语，偏 ASMR，语速慢 |
| michael | 男声，沉稳 |
| fenrir | 男声，有力、偏年轻 |
| xiaoxiao / yunxi | 中文女声 / 男声（试用，效果不如英文） |

用户选定后，配音都加 `--voice <名字>`；嫌快可以加 `--speed 0.9`。也可以直接写 Kokoro 的原始声音 ID（如 `af_sarah`、`bf_emma` 英音）。想提前装好：`python3 voice.py setup`。

## ElevenLabs 第一次使用
- `python3 voice.py set-key`：在终端里粘贴 API Key（不显示、只存本机、权限 600）。也可以用环境变量 `ELEVENLABS_API_KEY`。
- **绝不要把 Key 发在聊天里或写进文件**。用户在聊天里贴了 Key，提醒对方去后台作废重建。
- `python3 voice.py voices` 列出声音；`python3 voice.py balance` 查剩余额度和重置日期（返回里的 say 可直接转述）。每次查询和每次正式配音后，余额都会存到 `~/.config/reelcrew/voice-status.json`，制片（act.py next）发现少于 2000 字符会提醒。

## 步骤
1. 脚本 `.txt` 一行一句，`#` 开头的行跳过。一句别太长（一般 ≤ 20 个英文词或 30 个汉字）。
2. 生成：`python3 voice.py make script.txt --voice <声音名>`（免费 Kokoro）；ElevenLabs 用 `--voice <voice_id>`（可加 `--model`，默认 eleven_multilingual_v2）。
   导入：音频一句一个文件，按文件名排好序（如 01.mp3、02.mp3），`python3 voice.py import script.txt 录音文件夹/`，核对返回的「文件 ↔ 句子」对应关系。
3. 输出文件夹里有 `line-01.mp3 …` 和 `manifest.json`，交给分镜师 / 剪辑师。

## 规则
- 同一句、同一声音、同一模型生成过就复用，不重复扣费；改了哪句只重做哪句（Kokoro 也一样）。
- 超时或断网不自动重试（防重复扣费），原命令再跑一次即可续做。
- 单次超过 `--max-chars`（默认 3000 字符）会停下，确认后再调大。

## 缺 Key 时
脚本发现没有 Key 会主动处理：在终端里直接运行，它会当场问你要不要粘贴（不显示、存本机、权限 600）；由 AI 助手调用时，它返回 `"need_key"`（退出码 5），里面有 `ask_user` / `if_yes` / `if_no`。
助手看到 `need_key` 时：用大白话问用户有没有 Key；有，就请用户在自己的终端运行 `if_yes` 里的命令；没有，就把 `if_no` 里的替代方案列给用户选。**绝不要让用户把 Key 贴进聊天。**
