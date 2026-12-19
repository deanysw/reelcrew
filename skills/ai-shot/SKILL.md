---
name: ai-shot
description: AI 摄影师。分镜师发现缺镜头时，用 AI 视频模型把缺的画面生成出来并收进素材库。推荐 Seedance，也可以用已连接的视频工具 MCP（如 LibTV）或任何网站生成后导入。用户说“缺镜头/AI 补镜头/生成镜头”时使用。
---
# AI 摄影师（ai-shot）

脚本：`<skills 文件夹>/ai-shot/scripts/ai_shot.py`（素材库先按 content-library 初始化）。

## 什么能补，什么不能补
- **能补**：场景、氛围、人物动作、开头钩子。比如户外徒步、通勤路上、拆礼物、旅行打包。
- **不能补**：产品本身的特写和功能证明（插线、充电指示、尺寸对比等）。AI 画不准产品，会误导买家。这类缺口留在补拍清单里，让人去拍。
- 画面里不要出现文字、Logo、别家品牌。

## 步骤
1. 从分镜师的缺口清单里挑出「能补」的句子，跟用户确认一遍要补哪几个。
2. 建需求：`python3 ai_shot.py brief --line "台词" --need "缺的画面" --ref <同批镜头id> --ratio 9:16 --seconds 5 --out 需求/<名字>/ --prompt "英文描述词"`
   - `--ref` 选 1–2 个同一批素材里的镜头，作为光线、色调参考。
   - 描述词写清：主体、动作、场景、光线、机位、镜头运动；结尾加 `no text, no logos`。
3. 生成，三选一（看用户有什么）：
   - **API（推荐 Seedance）**：`python3 ai_shot.py generate 需求/<名字>/request.json`。第一次先 `set-key` 在终端粘贴 BytePlus ModelArk 的 API Key，或设环境变量 `ARK_API_KEY`。用国内火山方舟（不是 BytePlus 海外版）时，再设 `ARK_BASE_URL=https://ark.cn-beijing.volces.com/api/v3`，Key 也用火山方舟控制台的。可用 `--model` 换模型，`--dry-run` 不扣费检查一遍需求（占位视频不会进素材库）。
   - **MCP**：如果你（AI 助手）已经连了视频生成工具的 MCP（如 LibTV），用 request.json 里的 prompt、ratio、seconds 和参考图调用它，拿到视频文件后：`python3 ai_shot.py import <视频> --name <名字> --request 需求/<名字>/request.json --via mcp --tool <工具名>`
   - **手动**：把 prompt 和参考图给用户，用户在任意网站生成并下载后：`python3 ai_shot.py import <视频> --name <名字> --request 需求/<名字>/request.json`
4. 生成的视频自动放进素材库的 `AI镜头/` 并切好镜头。交给场记打标，AI 镜头会自动带上 `ai_generated` 标记。
5. 回到分镜师，把新镜头填进剪辑计划。

## 规则
- 生成要花钱：一次只生成用户确认过的镜头；网络中断时先 `status` 查任务，别直接重跑。
- 每次生成都记在 `.clipmind/ai-shots.json`（用的工具、描述词、对应台词），方便复用和追溯。
- 成片里用了 AI 镜头，剪辑师会在结果里报告数量。发布时按平台要求打上「AI 生成内容」标注。
- 不想要 AI 镜头时，分镜师用 `act.py find ... --no-ai`。

## 缺 Key 时
脚本发现没有 Key 会主动处理：在终端里直接运行，它会当场问你要不要粘贴（不显示、存本机、权限 600）；由 AI 助手调用时，它返回 `"need_key"`（退出码 5），里面有 `ask_user` / `if_yes` / `if_no`。
助手看到 `need_key` 时：用大白话问用户有没有 Key；有，就请用户在自己的终端运行 `if_yes` 里的命令；没有，就把 `if_no` 里的替代方案列给用户选。**绝不要让用户把 Key 贴进聊天。**

## 和实拍放在一起时
AI 生成的画面如果出现产品，颜色、外形、Logo 位置要和实拍一致；对不上，观众一眼就会出戏。需求里写清产品外观（照 products.md），出片后看一遍；还是对不上，就让 AI 镜头里不出现产品，只拍场景和氛围。
