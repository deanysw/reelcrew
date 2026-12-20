---
name: shot-tag
description: 旧名字，兼容保留。和 clipmind-tag 是同一件事（给镜头打标签）。只在用户点名 shot-tag 时使用；用户只是说要打标时，用 clipmind-tag。
---
# 场记（shot-tag，旧名字）

> 这个 Skill 只为兼容旧说法保留，以后会去掉。打标现在由 ClipMind 的 `clipmind-tag` 负责，标签格式和校验完全一样。

脚本：`<skills 文件夹>/content-library/scripts/act.py`。标签格式见 `content-library/references/tag-schema.md`（开工前必读）。

## 步骤
1. 读 `<素材文件夹>/.clipmind/products.md`，记住每个产品的识别特征。
2. `python3 act.py pending --limit 20`，逐张打开 `sheet` 图片（左中右 = 镜头开头、中间、结尾）。
3. 每个镜头单独看、单独写，不要把相邻镜头混在一起。把结果写成一个 JSON 数组文件。
4. `python3 act.py tag --file tags.json --by <你的名字或模型名>`。有问题整批不写入，按提示改好再提交；`--partial` 只写通过的。
5. 重复直到 `pending` 为 0，报告：打了多少、多少需要人工确认。

## 判断原则
- 只写看得见的事实。拿不准的写进 `notes`，`risk_status` 填「需要人工确认」。
- 画面里本来就没有产品（纯场景、氛围、人物）填「无产品」，可以标「可直接使用」。
- 画面里有东西像产品但认不出，填「未识别」，它不能标「可直接使用」。
- 竞品、他人商标、模糊、过暗、穿帮镜头：`画面不可用` 或 `需要人工确认`。
