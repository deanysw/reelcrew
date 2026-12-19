---
name: script-match
description: 分镜师。读编导写好的脚本（或配音清单），按每一句的意思从素材库挑最合适且没用满的镜头，写出剪辑计划 plan.json 并校验。用户说“给脚本配镜头/选素材”时使用。
---
# 分镜师（script-match）

脚本：`<skills 文件夹>/content-library/scripts/act.py`。计划格式见 `script-match/plan-format.md`。

## 步骤
1. 把脚本拆成句，和配音的 `manifest.json` 一一对应（有配音时句数必须相同）。
2. 每一句判断它的作用（hook / pain / demo / proof / scene / cta），用 `act.py find "这句的关键画面" --usage <作用>` 找候选。
3. 打开候选的 `sheet` 预览图确认画面真的在说这句话；画面和台词对不上宁可换句式也不要硬配。
4. 每句放 1–3 个镜头；同一条视频不重复用同一个镜头；开头一句优先选 hook_score 高的。
5. 写 `脚本/plan-<脚本名>.json`（和脚本放一起，`voice` 写配音文件夹的相对路径），运行 `act.py check` 直到 `ok: true`。
6. 找不到合适镜头的句子：在 plan 里这句写 `"missing": "缺什么画面"`，出片时自动出字卡并生成补拍清单。不要用不相关的镜头凑。
   镜头里只有一段合适时，用 `{"id", "in", "out"}` 只取那一段（格式见 plan-format.md）。
7. 缺口里属于场景、氛围、人物动作的，可以交给 AI 摄影师（ai-shot）生成；产品特写和功能证明只能补拍。
