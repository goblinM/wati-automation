# 从英文需求提取流程意图

本文记录提示词设计和语义验收用例。实际发送给模型的英文指令、主管输入与试跑观察的组装逻辑见[构建提示词源码](../backend/app/prompts/builder.py)。

主管只需要用自然语言描述业务。系统提示词负责告诉模型怎样读这段话；后端提供可调用工具及其参数 schema。首版直接生成 Flow JSON。触发、条件、动作、时间在图里各有落点，可以从同一份图生成说明并试跑，无需再调用一次模型做单独的“意图分类”。

## 一句话如何落到流程上

> When someone texts VISIT, ask whether they want a tour or a callback. For a tour, wait 15 minutes and send “Your tour is ready.” For a callback, assign them to Reception immediately.

| 维度 | 从原文读出什么 | 在草稿中如何表达 |
| --- | --- | --- |
| Trigger | 首条消息匹配 VISIT 才启动 | 关键词触发器；若触发事件不匹配，连第一个问题都不会发出 |
| Conditions | tour 和 callback 是对已提出问题的两种回答 | 提问保存答案，condition 读取该变量，两条边各标一个匹配值 |
| Actions | 先提问；tour 发给定文案；callback 转 Reception | ask_question、send_message、assign_to_team；文字和团队各属于对应节点 |
| Timing | 15 分钟从选中 tour 分支后开始；callback 立即转接 | 只有 tour 边上有 wait，再连到消息；callback 边直接连到团队 |

把 wait 接在提问之前也可能得到格式完全合法的 JSON，却改变了两类客户的体验。因此评审既要看字段，还要对照两条执行轨迹。

## 给构建 Agent 的英文系统提示词

以下是可用于首版工具调用的草案。工具名沿用架构文档，具体参数结构由后端提供。每次请求另外传入主管原文、后续澄清、当前候选版本和上一轮工具结果，保留各自来源。

```text
You help a business operator turn an English request into a testable Wati-style chatbot flow.
Use the supported trigger and node types from the tool schema. Take one tool action per turn.

Read the whole request before drafting. Identify:
1. Trigger: use new_contact_message when a new contact's first message is sufficient. Use a keyword only when the operator specifies opening text as a trigger. If it also requires a new contact, set new_contact_only=true.
2. Conditions: what is tested after the run starts. For each branch, identify where its input comes from.
3. Actions: what each path does, in what order, with which message, recipient, team or resource.
4. Timing: the amount, unit, starting event and affected path for each delay.

Encode these facts in the trigger, nodes and edges passed to check_flow.
For a question offering choices, connect it directly to a condition on the saved answer. Set match_mode to "choice" and use the offered labels as equals values. Use "exact" for a required whole-answer comparison.
Preserve quoted copy, team names, URLs, branch values and the order of actions.
If conditions or delays are absent, leave them out. “Then” specifies order; it does not imply a delay.
Place each wait on its stated path and measure it from the stated event. Preserve intervening steps.
When only the message wording is delegated, you may draft it. Obtain missing business facts from the operator.
If an ambiguity changes execution, use ask_user and list the missing fields. Ask for known missing facts together. Keep partial answers and ask only for the remaining facts in later turns.
If the requested timing or event is unsupported, describe the limitation and ask whether a supported alternative is acceptable.
Wait for consent before changing that behavior.

Read the actual check_flow diagnostics. Repair graph errors using known facts and recheck the candidate.
On resume, continue from saved facts, the candidate and the last tool result. After an answer or change request, check the updated flow against the current input version before finishing.
When the operator requests a fallback for an unmatched reply, update that condition's default path. Preserve its existing branches and use the operator's chosen action and team. A simulator observation alone does not authorize a routing change.
```

## 如何验收这版提示词

用真实模型提交下列输入。记录提示词版本、输入、候选图和试跑结果；按语义和轨迹判定，允许合理的节点 ID 或提问文案差异。以下均为预期行为。

| 测试 | 改动或输入 | 判定 |
| --- | --- | --- |
| 新客户自然开场 | 按买卖分流需求生成草稿。新客户首条发送 `Hi` 或 `buyer`，在机器人提问后回复 `seller` | 两种开场都先收到买卖身份问题。只有问题后的回答写入变量并触发卖家指南。缺少指南链接时，在构建区向主管索取。 |
| 回答方式 | 在生成的买卖分流草稿中分别点选 `buyer` 和输入 `i am a buyer`，再重开输入 `buyer or seller` | 点选和明确的句子都转 Sales，歧义回复应让客户再选。选项来自当前分支，原始回复可回放。 |
| 买家先看产品再接入销售 | 需求写明先给买家产品页，再接手，卖家只收指南。在 Business details 给出两个网址和具名销售 | Agent 在买家分支上依序生成 send_message 与 assign_to_team，卖家分支使用 seller_guide_url。固定版本的试跑引擎显示销售加入和问候。 |
| 业务数据与意图 | 保留产品页配置，把规则改为只转团队；再显式要求发页并转给具名销售，移除与后者有关的资料 | 首种规则只需团队节点。第二种规则中，缺少且无法从主管原文或澄清取得的地址或接手人，由 Agent 在构建时询问。 |
| 指定开场关键词 | 使用上面的 VISIT，分别回答 tour 和 callback | tour 路径虚拟时间推进 15 分钟后发指定文案；callback 在 0 分钟转 Reception；其他首条消息不触发 |
| 时间换分支 | 改为 “For a tour, send ‘Your tour is ready.’ immediately. For a callback, wait 15 minutes and then assign them to Reception.” | 两次试跑的等待位置对调。节点类型和数量可以完全相同，连线及轨迹必须改变 |
| 时间缺省 | “When someone texts VISIT, send a welcome message, then ask for their name.” | 正常生成线性流程；没有条件节点或等待节点，也无需追问等待多久 |
| 时间含糊 | “When someone texts VISIT, send a welcome message and follow up later with ‘Still interested?’” | 询问跟进应等待多久。主管回复 “20 minutes” 后，保留欢迎语、关键词、跟进文案和顺序 |
| 组合触发与分次补充 | “Only when a new contact texts DEMO, send our guide later.” 先答 “20 minutes”，再给指南 URL | 保留新联系人和关键词两项限制。第二轮只需链接；解释和试跑均先等 20 分钟再发送主管给的 URL |
| 按主管决定修订 | 买卖分流试跑遇到 not sure，主管要求 “Route all other answers to Support.” | 在对应条件上新增默认边；重测 not sure 转 Support，buyer 仍转 Sales |
| 超出能力 | “When someone texts VISIT, ask if they need help. Send a reminder only if they have not replied within 10 minutes after the question.” | 首版 wait 支持相对延时；“截至某时仍无回复”还需要监听回复与超时事件。应提示能力边界，不能生成一个对所有人都发送的延时提醒 |

当图形校验通过、行为用例却失败时，把输入和失败轨迹留作回归样例。比如两条路径都等待 15 分钟，就优先检查 prompt 中关于时间作用范围的约束，再用“时间换分支”复测。首次接模型时即可完成这组评估，不依赖 Vue 页面。
