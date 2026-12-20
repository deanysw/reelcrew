# 成片档案和真实时间线（ReelCrew 0.4.0 起）

每次 `act.py render`（试片、样片、正式版都算）出片成功后，会在素材库里留一份档案：

```
<素材库>/.clipmind/outputs/<成片文件 sha256 的前 12 位>/
  manifest.json        这是哪条成片：种类（trial / sample / final）、计划编号、编导任务、版本号、画幅、时长、确认来源、软件版本
  plan.json            出片那一刻的剪辑计划（原样复制）
  voice-manifest.json  配音清单（每句文字和音频摘要）
  script.txt           配音用的稿子原文
  brief.json           编导单当时的那一版（有编导任务时）
  timeline.json        真实时间线：成片里每一段是哪个镜头、原片哪几秒、定格了多久，对应哪句台词
```

档案按**成片文件的内容**命名，不按文件名。所以同一个文件名重出成 B 版，A 版的档案原样保留。都是小文本文件，不复制视频和音频。
同一份内容出了第二次（换名字或重跑），沿用第一次的档案，记下其他文件名（`also_written_as`）。

查一条成片当时是怎么做的（只读）：

```bash
act.py trace 成片/xxx.mp4      # 按文件内容查
act.py trace 3f2a9c1e5b7d       # 文件已经不在了，用 sha256（至少 8 位）查
```

`level` 有三种：
- `archive`：有完整档案。`changed_since` 会列出之后改过的计划、稿子、编导单，一律以档案里的为准。
- `ledger_only`：0.4.0 之前出的片，只记了计划、版本和时间，稿子和切点不能还原。
- `unknown`：这个库没出过这个文件。可能是别的库出的，也可能出片后被别的软件剪过、转码过。这种视频只能当外部视频，不能对照时间线。

## timeline.json（schema `reelcrew/timeline-1`）

```json
{
 "schema": "reelcrew/timeline-1",
 "video": {"sha256": "...", "size": "1080x1920", "fps": 30, "seconds": 7.43},
 "template": null,
 "lines": [{"n": 0, "text": "...", "caption": null, "t_in": 0.0, "t_out": 3.21, "audio": "line-01.wav", "audio_sha256": "..."}],
 "segments": [{"n": 0, "line": 0, "kind": "shot", "t_in": 0.0, "t_out": 3.2333,
               "shot": "c62489b49f-01", "source": "原片/a.mp4", "source_sha256": "...",
               "src_in": 12.4, "src_take": 3.0, "freeze": 0.233,
               "speed": 1.0, "crop": {"x": 0.5, "y": 0.5, "zoom": 1.0}, "motion": null,
               "transition": {"in": null, "out": null}}],
 "overlays": [],
 "audio": {"voice": [{"n": 0, "file": "line-01.wav", "sha256": "..."}], "gap": 0.15,
           "bgm": {"file": "music/a.mp3", "sha256": "...", "volume": 0.12, "ducking": null}, "sfx": []},
 "captions": {"on": false, "style": null}
}
```

- 时间单位都是秒。`t_in` / `t_out` 是成片里的时间，按帧对齐；`src_in` 是原片里的绝对秒数，`src_take` 是从原片取了多少秒，`freeze` 是镜头不够长时定格补的秒数。
- `kind`：`shot` 是镜头，`placeholder` 是缺镜头的字卡（带 `missing`）。
- 缺省值就是现在的出片效果：硬切、原速、居中填满（`crop` 中心 0.5/0.5、不放大），没有运动、转场、叠加和模板。

### 给以后的剪辑能力预留的字段
剪辑升级和新手模板往这里填，含义固定：
- `segments[].speed`：变速倍率。
- `segments[].crop`：`{x, y, zoom}`，裁切中心（0–1）和放大倍数。
- `segments[].motion`：null 或 `{zoom_from, zoom_to, x_from, y_from, x_to, y_to}`，推近、慢推。
- `segments[].transition`：`{in, out}`，每侧为 null 或 `{type, seconds}`。
- `overlays[]`：`{type, t_in, t_out, text, style, segment}`，大字标题、贴纸、字幕样式等叠加。
- `template`：null 或 `{id, version}`。
- `audio.bgm.ducking`：null 或 `{to, attack, release}`；`audio.sfx[]`：`{file, sha256, t, volume}`。

规矩：读的一方不认识的字段一律忽略；新增字段加在对应层级，不改已有字段的含义。
