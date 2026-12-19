# 镜头标签格式（clipmind/v1）

每个镜头一个 JSON 对象，提交时放进数组：

```json
{
  "id": "c62489b49f-01",
  "shot_title": "手把充电宝塞进外套口袋",
  "description": "一只手把白色方形充电宝放进灰色外套口袋，口袋没有鼓起",
  "product": "示例产品",
  "scene": "室内 客厅",
  "action": "放进口袋",
  "shot_type": "特写",
  "selling_points": ["小巧", "便携"],
  "script_usage": ["demo", "proof"],
  "hook_score": 6,
  "risk_status": "可直接使用",
  "notes": ""
}
```

| 字段 | 必填 | 规则 |
|---|---|---|
| id | 是 | 来自 `pending` |
| shot_title | 是 | 一句话标题，方便人扫一眼 |
| description | 是 | 只写看得见的事实，不写「可能」「无法确认」 |
| product | 是 | products.md 里的 `##` 名字；画面里没有产品填「无产品」；有但认不出填「未识别」 |
| scene | 是 | 地点或环境 |
| action | 是 | 画面里发生的动作 |
| shot_type | 是 | 特写 / 近景 / 中景 / 全景 / 第一人称 |
| selling_points | 是 | 这个镜头能证明的卖点，列表；证明不了任何卖点就写 `[]` |
| script_usage | 是 | 列表，只能用 hook(开头抓人) pain(痛点) demo(演示) proof(证明) scene(场景) cta(行动号召) |
| hook_score | 是 | 1–10 的整数，适合当开头的程度 |
| risk_status | 是 | 可直接使用 / 需要人工确认 / 产品形态存疑 / 画面不可用 |
| notes | 否 | 拿不准的地方写这里 |

可以加自己需要的字段（如 `camera_angle`、`visible_objects`），会原样保存，搜索时也会用到。
