# 剪辑计划 plan.json

```json
{
  "title": "three-chargers-v1",
  "voice": "script",
  "lines": [
    {"text": "Stop carrying three chargers.", "shots": ["c62489b49f-01"]},
    {"text": "One bank does it all.", "shots": ["01b6b9d3aa-01", "c62489b49f-03"]},
    {"text": "Get yours today.", "shots": ["c62489b49f-02"]}
  ],
  "bgm": "music/upbeat.mp3",
  "bgm_volume": 0.12,
  "captions": true,
  "format": "9:16"
}
```

- `voice`：配音输出文件夹（相对 plan.json 的路径）。不配音时去掉，并给每句写 `"seconds": 2.5`。
- `lines[].shots`：按顺序播放，这一句的时长平均分给这些镜头。镜头不够长会定格补足。
- `lines[].caption`：字幕文字，默认用 `text`。`"captions": false` 关闭字幕。
- `bgm` 可选，有配音时默认音量 0.12。`gap` 句间停顿秒数，默认 0.15。
- `format`：画幅，`9:16`（默认）`3:4`（小红书）`4:5` `1:1` `16:9` `4:3`，或直接写 `1080x1440`。`fps` 默认 30。
- `caption_style`：libass 样式，默认 `Fontsize=13,Outline=2,Shadow=0,MarginV=70,Bold=1`。
