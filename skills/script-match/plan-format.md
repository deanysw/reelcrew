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
- `caption_position`（开了字幕才有用）：`bottom`（默认，偏下）、`middle`、`top`（最上面）。字幕挡住产品时先改这个。
- `caption_style`（开了字幕才有用）：libass 样式，默认 `Fontsize=13,Outline=2,Shadow=0,MarginV=70,Bold=1`。位置用 `caption_position` 改，不要在这里写 `Alignment`。
