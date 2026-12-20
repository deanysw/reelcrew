# 剪辑计划 plan.json

```json
{
  "title": "three-chargers-v1",
  "voice": "script",
  "lines": [
    {"text": "Stop carrying three chargers.", "shots": ["c62489b49f-01"]},
    {"text": "One bank does it all.", "shots": ["01b6b9d3aa-01", "c62489b49f-03"]},
    {"text": "Clip it on your bag.", "shots": [{"id": "9a1c2e7f00-04", "in": 1.2, "out": 3.5}]},
    {"text": "Charge on a snowy trail.", "missing": "手拿产品走在雪地里"},
    {"text": "Get yours today.", "shots": ["c62489b49f-02"]}
  ],
  "bgm": "music/upbeat.mp3",
  "bgm_volume": 0.12,
  "format": "9:16"
}
```

- `voice`：配音输出文件夹（相对 plan.json 的路径）。不配音时去掉，并给每句写 `"seconds": 2.5`。
- `lines[].shots`：按顺序播放，这一句的时长平均分给这些镜头。镜头不够长会定格补足。
- 固定某个镜头的时长：写成 `{"id": "...", "seconds": 1.0}`。这句里其他没写 seconds 的镜头平分剩下的时间；合计超过这句的长度时，`check` 会报错。切点按帧对齐。可以和 `in` / `out` 一起用。
- 只用镜头的一段：把镜头写成 `{"id": "...", "in": 1.2, "out": 3.5}`，单位是秒，从这个镜头自己的开头算。长镜头、一镜到底的原片尤其要用，只取最能说明这句话的那几秒。
- 实在没有合适的镜头：这一句写 `"missing": "缺什么画面"`，不写 shots。出片时这句会是深色字卡，上面写着「【待补拍】…」（不加字幕时也会显示），同时在成片旁边生成「成片名-补拍清单.md」。有缺镜头的片子只算样片，不记用量、不算成片。
- `lines[].text` 要和配音记录（manifest）里同一句**逐字一致**、顺序一致（空格和换行不算）。想让屏幕上的字和念的不一样，改 `caption`，不要改 `text`。
- **字幕默认不加**。用户要字幕时，在 plan 里写 `"captions": true`。`lines[].caption` 是字幕文字，默认用 `text`。
- `bgm` 可选，有配音时默认音量 0.12。`gap` 句间停顿秒数，默认 0.15。
- `format`：画幅，`9:16`（默认）`3:4`（小红书）`4:5` `1:1` `16:9` `4:3`，或直接写 `1080x1440`。`fps` 默认 30。
- `caption_style`（开了字幕才有用）：libass 样式，默认 `Fontsize=13,Outline=2,Shadow=0,MarginV=70,Bold=1`。

## 剪辑手法（0.5.0 起，全部默认关闭）
不写这些字段，出片和以前一模一样。新手模板以后就是把这些字段预先填好；进阶用户也可以逐个镜头手动写。每个手法实际怎么用的，都记在成片档案的 timeline.json 里。改了任何一项，版本号会变，之前的试片确认不再有效。

```json
{
  "fit": "slow",
  "motion": "push",
  "transition": "flash-lines",
  "hook_title": {"text": "Stop carrying 3 chargers", "seconds": 2.5, "style": "outline"},
  "bgm_duck": true,
  "sfx": [{"on": "cuts", "sound": "whoosh", "volume": 0.4}, {"on": "title", "sound": "pop"}],
  "lines": [
    {"text": "...", "shots": [{"id": "c62489b49f-01", "crop": {"x": 0.5, "y": 0.35, "zoom": 1.2}, "motion": "punch"}]}
  ]
}
```

- `fit`：镜头比这句台词短时怎么办。`"freeze"`（默认）定格补足；`"slow"` 先放慢，最多慢到 0.7 倍，还不够再定格。
- `motion`：每个镜头的运镜。`"push"` 慢慢推近（放大 10%），`"pull"` 慢慢拉远，`"punch"` 直接放大 12%（强调）。放大是以 `crop` 的中心为准的，产品不在画面正中时，给那个镜头写 `crop` 的 x/y 指向产品，否则放大会把产品裁出画面，`"none"` 不动。单个镜头可以另写 `motion` 覆盖。
- `transition`：`"flash-lines"` 每句开头闪白一下（第一句除外）。单个镜头写 `"transition": "flash"`。
- `hook_title`：开头大字，最多两行，两行长度尽量一样，放不下会自动缩小字号。`position` 默认 `"top"`（画面上方，避开平台顶部按钮），挡住产品时改 `"middle"` 或 `"bottom"`。`seconds` 0.5–6 秒；`style` 为 `"outline"`（白字黑边，默认）或 `"box"`（白底黑字）。字体和字幕共用（`caption_font` / `caption_fontfile`）。
- `bgm_duck`：`true` 时有人声的地方背景音乐自动压低约 9 dB，人声停了再回来。需要同时有配音和 `bgm`。
- `sfx`：音效。`on` 为 `"cuts"`（每次换镜头）、`"lines"`（每句开头）、`"title"`（开头大字出现时）；也可以写 `"t": 秒数` 或 `"line": 第几句`。`sound` 用内置的 `whoosh`（嗖）/ `pop`（啵）/ `click`（咔）/ `ding`（叮），都是程序现场合成、没有版权问题；也可以写自己的音效文件路径。`volume` 默认 0.5。
- 镜头级字段：`crop` `{"x", "y", "zoom"}` 裁切中心（0–1，0.5 是正中）和放大倍数（1–3），主体不在画面中间时用；`speed` 0.5–2 倍速；`motion`、`transition` 同上。

### 剪辑风格字段（模板用，也可以手写）
- `captions` + `"caption_mode": "pop"`：大字幕，画面中下方一次 1–3 个词，正在念的词变色（`caption_color`，ASS 的 BGR 十六进制，默认 `00D7FF` 黄色）。逐词时间按每句配音时长和词长估算。
- `pulse`：`"beat"` 画面跟背景音乐节拍放大 12% 再还原（估不出节拍就每 1 秒一次）；也可以写秒数。镜头写了 `motion` 的不受影响。
- `look`：调色，`"warm"`（暖色、轻暗角）/ `"cool"` / `"punchy"`（高饱和高对比）。
- `transition`：多了 `"dip"`，每次换镜头柔和地过一下白（0.3 秒）。
- `hook_title.style`：多了 `"thin"`，细字小标题。
- `layout`：`"split"` 时，有两个镜头的句子上下分屏同时播放，`lines[].labels` 写两个小标签（如 `["Before", "After"]`）；只有一个镜头的句子照常全屏。
