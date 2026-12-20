# ReelCrew

**一个人，就是一支短视频团队。** One human. One video crew.

> ReelCrew 是 **Crew 系列**的第一支 AI 团队。

🌐 产品主页：https://deanysw.github.io/reelcrew/

> AI 短视频团队 · 7 位 AI 成员，把原始素材变成能直接发 TikTok、抖音、小红书、Reels、Shorts、视频号的短视频

9 个开箱即用的 AI Skill，把「一堆原始视频」变成「能直接发的短视频」。竖屏、方形、横屏都行，按平台选画幅。
适用于 Codex、Claude Code 等支持 Skill 的 AI 助手。素材放在哪都行：本机文件夹、移动硬盘、NAS、网盘同步目录。

```
原始素材 → 剪辑助理 → 场记 → 编导 → 配音师 → 分镜师 →（缺镜头）AI 摄影师 → 剪辑师 → 短视频成片
```

| 成员 | Skill | 做什么 |
|---|---|---|
| 制片（总入口） | `producer` | 看你现在到哪一步，带你走下一步；卡住了给办法 |
| 素材管理 | `clipmind` | 把任意文件夹变成素材库；找镜头、看用量 |
| 剪辑助理 | `clipmind-ingest` | 按画面变化把原片切成镜头，生成三帧预览图 |
| 场记 | `clipmind-tag` | AI 看图写标签：画面、产品、用途、能不能用 |
| 编导 | `script-write` | 先写编导单（观众、场景、要改变的看法），给三个真正不同的角度并推荐一个；每句话都有产品卡依据和画面证据，缺画面就写补拍单；选定后才配音 |
| 配音师 | `voiceover` | 脚本逐句生成配音：默认免费的 Kokoro AI 声音（5 个声音可选，不用密钥）；也能用 ElevenLabs，或导入任何配音/真人录音 |
| 分镜师 | `script-match` | 每句台词挑最合适、没用满的镜头，写剪辑计划 |
| AI 摄影师 | `ai-shot` | 缺镜头时用 AI 视频模型生成：推荐 Seedance，也支持视频工具 MCP（如 LibTV）或手动导入 |
| 剪辑师 | `auto-edit` | 合成成片：镜头 + 配音 + 音乐，字幕默认不加、要的话一句话打开，画幅可选 |

> 素材管理、剪辑助理、场记这三个岗位由 [ClipMind](https://github.com/deanysw/clipmind) 的 Skill 担任。以前的名字 `content-library`、`shot-split`、`shot-tag` 暂时还能点名使用，结果完全一样，以后的版本会去掉。

## 安装（3 分钟）

需要一台装了 Python 3 的电脑（Mac 自带）。FFmpeg 不用自己装，Skill 发现缺了会自动安装。

```bash
git clone https://github.com/deanysw/reelcrew.git
cd reelcrew && ./install.sh     # 装到 ~/.codex/skills 和/或 ~/.claude/skills
./tests/smoke.sh                       # 可选：用生成的测试视频跑一遍全流程
```

## 开始用

不知道从哪开始？直接对 AI 助手说：**「用 ReelCrew 帮我做个短视频」**。
制片（`producer`）会先看清现在到哪一步，用大白话一步步带你走，缺什么（素材、产品信息、配音密钥）会主动问你、给你办法。

熟悉以后也可以直接点名岗位：

1. 「用 clipmind 把 `~/Videos/素材` 设成素材库」→ 然后在 `.clipmind/products.md` 写清你的产品长什么样
2. 「用 clipmind-ingest 把新素材拆条」
3. 「用 clipmind-tag 把待打标镜头都打完」
4. 「用 script-write 给我的产品写三版 TikTok 脚本」
5. 「用 voiceover 给 script.txt 配音，先试跑」
6. 「用 script-match 给这个脚本选镜头」
7. 缺镜头时：「用 ai-shot 把缺的场景镜头补上」
8. 「用 auto-edit 出片，抖音和小红书各一版」

## 同时做几个产品

每个素材文件夹就是一个项目。**在哪个素材文件夹里运行，就只处理哪个库**（子文件夹也一样），不会跑到最近一次 `init` 的另一个库。
每次返回都带 `project`：库的路径、产品、是怎么选中的。顺序是：本次命令的 `--library` > 环境变量 `CLIPMIND_LIBRARY` > 当前文件夹 > 最近使用记录。
在甲库里却用 `--library` 指向乙库时，会先停下来列出两边，什么都不写；确认要处理乙库，再加 `--confirm-library`。
不在任何库里、又有好几个库时，会请你选；硬盘没接上时，会请你接上，不会新建空库。

## 试片、确认、正式版

1. 出试片：`act.py render plan.json --out 成片/名字-试片.mp4 --no-ledger`。试片会记住它是哪一版（镜头和入出点、每句台词和字幕、配音音频、画幅、帧率、间隔、字幕样式、音乐）。
2. 你看过说可以：`act.py approve plan.json`，确认记在这一版上。
3. 出正式版：`act.py render plan.json --out 成片/名字.mp4`，记用量。

试片之后改了上面任何一项（文件名不变也算），旧试片和旧确认都作废，制片会带你重出试片；只改备注、JSON 键的顺序不算。
没出过试片的计划仍可直接出正式版；出过试片又想跳过确认，要用户明确说，再加 `--no-trial`。`--overwrite` 只是允许覆盖文件，不算确认。

台词、配音、稿子要逐句一致：`check` 和 `render` 会逐句比对 plan 的 `text`、配音记录和稿子，以及音频文件是不是配音时那一段。换词、换顺序、改数字、加否定词、少一句、音频被换都会被拦下并指出第几句；只差空格换行、或只改 `caption` 不受影响。不会自动重新配音。

## 画幅

剪辑师默认出 9:16，在 plan.json 写 `"format"` 或命令行加 `--format` 就能换：

| 画幅 | 尺寸 | 常见用途 |
|---|---|---|
| `9:16` | 1080×1920 | TikTok、抖音、快手、Reels、Shorts、视频号 |
| `3:4` | 1080×1440 | 小红书 |
| `4:5` | 1080×1350 | Instagram 信息流 |
| `1:1` | 1080×1080 | 方形帖子、商品主图视频 |
| `16:9` | 1920×1080 | B 站、YouTube 横屏 |

也可以直接写尺寸，如 `"format": "720x1280"`。原片会自动居中裁切填满画面。

## 设计原则

- **素材库单独开源**：底层是 [ClipMind](https://github.com/deanysw/clipmind)，`./install.sh` 会一起装好。只想管素材的人可以单独用 ClipMind。
- **原片只读**：不改、不搬、不复制原视频。所有数据在素材文件夹下的 `.clipmind/`（老的 `.reelcrew/` 照常能用）。
- **团队共享**：大家指向同一个文件夹（如 NAS），就共用同一份标签和用量；写入有锁，不会互相覆盖。
- **缺镜头，AI 来补**：只补场景和氛围，不碰产品细节；AI 镜头单独标记，用了几个一目了然。
- **配音不绑定服务**：默认免费的开源 Kokoro 声音，不用注册、不花钱；想要更好可以接 ElevenLabs；用别的工具或真人录音，导入就能接上后面的流程。
- **不重复扣费**：配音逐句缓存，改哪句只重做哪句；断网不自动重试。
- **防素材用烂**：每个镜头默认最多用 3 次，用满自动不再推荐。
- **密钥不进聊天**：API Key 只在终端输入，保存在本机（权限 600）。
- **只依赖 FFmpeg + Python 标准库**，换 AI 工具也能用。免费配音 Kokoro 装在自己单独的环境里，不动你的 Python。

## 数据文件

```
<素材文件夹>/.clipmind/
  products.md   产品识别卡（你来写）
  config.json   max_uses / 拆条上限
  index.json    镜头和标签
  ledger.json   镜头使用记录
  sheets/       每个镜头的三帧预览图
```

## License

Apache License 2.0 © 2026 Dean Yang

可以自由使用、修改和商用。转载或二次开发时，必须保留 LICENSE 和 NOTICE 文件（含原作者署名），并在改动过的文件里注明改动。
