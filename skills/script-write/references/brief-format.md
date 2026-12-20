# 编导 brief（创作简报 + 选题 + 主张证据）

每条视频一份，放在 `<素材库>/.clipmind/director/<任务名>/brief.json`。
这个文件夹在隐藏目录里，不会被当成原片或分镜。台词仍然放在 `脚本/<日期>-<角度>.txt`（格式不变），brief 只记录「为什么这么写」。

制片、编导、分镜师、剪辑师都读这一份。换一个对话、换一个 AI 接手时，不需要看原来的聊天记录，就能知道在做什么、为什么选这一版、还有什么没证实。

```json
{
  "schema": "reelcrew/brief-1",
  "task_id": "lumi-two-lights",
  "revision": 1,
  "product": "Lumi",
  "brief": {
    "platform": {"value": "TikTok", "source": "user"},
    "market":   {"value": "US", "source": "user"},
    "language": {"value": "en-US", "source": "user"},
    "seconds":  {"value": 30, "source": "user"},
    "voice":    {"value": "免费系统声音", "source": "user"},
    "goal":     {"value": "了解产品", "source": "user", "options": "了解产品 / 互动 / 商品点击 / 购买"},
    "format":   {"value": "9:16", "source": "default", "why": "TikTok 竖屏"},
    "price":    {"value": null, "source": null},
    "offer":    {"value": null, "source": null},
    "shop_link":{"value": null, "source": null}
  },
  "open_questions": ["有没有商品链接？没有的话结尾不说「点下面」"],
  "claims": [
    {"id": "F1", "type": "product_fact", "text": "可以切换暖光和冷光", "quote": "暖光与冷光可切换",
     "limit": "产品卡没写怎么切换、色温多少"},
    {"id": "O1", "type": "observation", "text": "素材里有暖色和冷色两种示意画面", "source": "f1bed5a2dd-01, f1bed5a2dd-02"},
    {"id": "H1", "type": "hypothesis", "text": "同一张桌子读写两用的人在意光色", "source": null}
  ],
  "angles": [
    {"id": "A", "core": "同一张桌子，两种光", "person": "白天写东西、晚上看书的人",
     "moment": "晚上合上电脑拿起书", "old_way": "用写字的冷光看书", "friction": "光太冷",
     "want": "一盏灯两种用法", "concern": "两种光差别大不大", "answer_shot": "暖冷对照",
     "viewpoint": "产品演示", "proof": "暖冷两个画面对照", "ending": "选择题",
     "hook": {"first_frame": "暖色画面", "first_line": "Same desk. Which light would you pick?",
              "question": "哪种光", "payoff_line": "L3"},
     "shots": ["f1bed5a2dd-01", "f1bed5a2dd-02"], "makeable": "ready", "risk": "只有示意图，不能说成实拍效果",
     "script": "脚本/20261220-两种光.txt"}
  ],
  "recommend": {"angle": "A", "why": "现有画面能直接对照两种光", "switch_if": "补拍到连续触控操作后，C 更有说服力"},
  "selected": null,
  "lines": [
    {"id": "L1", "text": "Same desk. Which light would you pick?", "claims": ["F1"], "purpose": "开头选择题"}
  ],
  "beats": [
    {"id": "B1", "lines": ["L1"], "shot": "f1bed5a2dd-01", "in": 0, "out": 1.5, "role": "illustration",
     "shows": "暖色条", "proves": null}
  ],
  "gaps": [
    {"line": "L5", "need": "触控切换的连续动作",
     "reshoot": {"framing": "近景，灯头和底座同框", "start": "暖光亮着，手在画外",
                 "action": "手指碰底座触控点", "end": "变成冷光", "hold": "动作前 1 秒、动作后 2 秒",
                 "must_see": "手指和灯光变化在同一个画面里"}}
  ]
}
```

## 字段说明

- `brief.*` 每项都写 `source`：`user`（用户这次说的）、`project`（项目里已有的）、`default`（默认值，要写 why）、`assistant`（你推的，要让用户确认）。不知道的写 `null`，**不要猜**。价格、优惠、商品链接尤其如此。
- `claims[].type`
  - `product_fact`：必须带 `quote`，并且是产品卡里这个产品段落的原话。数字和单位以 quote 为准。
  - `observation`：素材里看得见的东西，`source` 写镜头 ID。
  - `reference`：参考视频里看到的。
  - `data`：真实表现数据。
  - `hypothesis`：你推出来的人群、动机，待验证。
- `lines[].claims`：这句话靠哪些主张撑着。带数字的句子必须绑定写着这个数字和单位的 `product_fact`。
- `angles[]`：三个候选。`makeable` 填 `ready`（现有素材能直接做）、`reshoot`（要补拍）或 `confirm`（要用户确认事实）。`shots` 写这个角度离不开的镜头。
- `selected`：不要手写，用 `script_tool.py select` 生成。它会记下选的是哪版、谁选的、为什么，以及当时脚本的摘要。
- `beats[].role`：`proof`（证明）/ `illustration`（示意）/ `scene`（场景）/ `decoration`（装饰）。`proof` 要写 `proves`：证明哪条主张，证明到哪一步。
- `gaps[].reshoot`：补拍单，要写到拍摄的人不用再问就能拍。

## 程序会查什么

`script_tool.py brief-check <brief.json>`（只读）：

| 代码 | 含义 | 是否阻断 |
|---|---|---|
| PRODUCT_UNKNOWN / PROJECT_MISMATCH | 产品不在这个库的产品卡里，或 brief 写的是别的库 | 阻断 |
| FACT_SOURCE_MISSING | 事实在产品卡里找不到原话；或某句有数字说法，却没绑定事实 | 阻断 |
| FACT_VALUE_MISMATCH / NUMBER_UNIT_MISMATCH | 数字或单位和产品卡原文对不上（比如 25 小时、休息写成 25 分钟） | 阻断 |
| STALE_SELECTION / SCRIPT_TEXT_MISMATCH | 选稿之后脚本改过，或 brief 的句子和脚本不一致 | 阻断 |
| MAKEABLE_STALE | 标了可直接做，但离不开的镜头不存在、已用满，或是别的产品的镜头 | 阻断 |
| SHOT_WRONG_PRODUCT | 段落用了另一个产品的镜头 | 阻断 |
| ANGLES_TOO_SIMILAR | 两个角度差别太小 | 提醒 |
| NEEDS_REVIEW | 健康效果、效率承诺、操作方式、优惠稀缺、用户见证、对比优势这类说法，或证明镜头的标签不像证明 | 要人看一眼 |

程序不判断创意好坏，只查能可靠比较的东西。语义上拿不准的，标 NEEDS_REVIEW 交给人决定。
