# 架构与目录建议

2026-12-01 · v6 · 后端模块与依赖方向，沿用 v5 的 HTTP 和工具契约

## 一份草稿驱动三个结果

采用 Vue 3 + Vite 和 FastAPI + Pydantic。
**构建时**，模型通过工具起草和修改流程，主管提供缺失的业务事实。
**试跑时**，Python 读取指定版本的草稿执行；英文说明、校验结果和客户对话都对应这份 JSON。首版使用一个支持工具调用的模型提供方与进程内存储。

## Agent 如何工作

一次构建接收原需求、主管补充的事实、允许的节点类型、最新候选图和最近一次工具结果。
首版用模型 SDK 的工具调用接口和一个有上限的循环。服务端约束可用动作与退出条件；下一步动作和业务流程的内容由模型选择。

模型从主管原文辨认启动事件、分支条件、各路径动作和时间约束，直接编码进候选图。
系统提示词、字段落点和分支延时示例见 [意图提取设计](INTENT_PROMPT.md)。
工具参数以 Pydantic 模型为准；校验器检查参数和图结构，行为用例另外检查是否忠实表达原需求。

| 模型可选动作 | 后端处理 | 模型或用户拿到的结果 |
| --- | --- | --- |
| `check_flow(candidate)` | 解析候选 JSON，保存本次候选版本，检查图、节点参数、触发关键词和外部链接的来源 | 返回 `revision` 与结构化 `issues`，每项含 `code`、`severity`、`node_id`（适用时）、`message`。模型可以根据这些实际结果改图并再次调用。 |
| `ask_user(question, fields)` | 为本次问题分配唯一 question_id，列明缺少的字段，保留已有事实和候选，进入 `needs_input` | 可一次询问多个缺项。主管只回答其中一项时，保存答案，再用新的问题 ID 询问剩余项。首次检查前也可以提问。 |
| `finish(revision)` | 后端要求最新候选无阻塞项，并且其检查时记录的 checked_input_version 等于任务当前 input_version | 成功为 `ready`。主管补充后直接提交旧图返回 `STALE_INPUT` 工具诊断，须按最新事实重新 check_flow。 |

每次生成、补充、修订或恢复请求最多执行 **3 次模型调用**，每次接受一个工具动作；
得到 ready 或需要用户输入即结束本次请求。人工澄清可在同一任务中多轮进行。
模型网关超时或耗尽自动调用预算时，返回 `blocked` 和可恢复的原因（`MODEL_TIMEOUT` 或 `STEP_LIMIT`）。
主管点击 Continue building 才开启下一段预算。试跑直接读取已检查的图。

**缺资料的示例交互（设计预期）**：模型提交含“卖家指南链接待补”的卖家节点 → 工具返回 `MISSING_RESOURCE` 和节点 ID → 模型询问主管链接 → 主管补充 URL → 模型提交修订草稿 → 工具通过 → 模型完成提交。若问题是一条悬空边，模型可根据已有节点直接改图；两个问题会导致不同的下一步。模型也可以在首次检查前就发现资料不足并提问。

记录每次真实动作的序号、工具名、草稿版本、问题码和停止原因。Vue 可以在请求结束后一次展示这些事件，当前范围无需流式传输。
记录描述实际调用与返回值，供主管或面试官核对修复依据。

## Flow JSON 契约

一份图包含一个 `trigger`、一个指向入口节点的 `entry`、非空 `nodes` 和 `edges` 数组。
每个节点必须有唯一的非空字符串 `id` 和支持的 `type`。
所有连线的 `from`、`to` 均须引用图中节点。触发器在进入图前检查一次；客户后续回复只交给当前提问节点。

| 触发器 type | 参数 | 命中条件 |
| --- | --- | --- |
| `new_contact_message` | 无 | 模拟首条消息非空，且事件的 `is_new_contact` 为 true |
| `keyword` | 非空字符串 `keyword`；可选布尔值 `new_contact_only`，省略时为 false | 首条消息与关键词去首尾空白、忽略大小写后全文相等。若 new_contact_only 为 true，还要求事件的 is_new_contact 为 true；两项同时满足才启动。 |

买卖分流规则中，主管只要求“新联系人发来消息”，因此触发器为 `new_contact_message`。机器人提问后才使用 `buyer` 和 `seller` 匹配分支。模型若提出一个在主管原文、澄清或修订指令中找不到的关键词，构建工具返回 `UNVERIFIED_KEYWORD`，要求修复或澄清。一个词在原文中出现时，它是开场限制还是后续选项，仍由构建 Agent 根据上下文判断。

“仅限发来 DEMO 的新联系人”保存为 `{"type":"keyword","keyword":"DEMO","new_contact_only":true}`。
试跑返回适用条件的逐项结果；不匹配时仍保留用户输入的测试事件。
老联系人发送 DEMO 时，轨迹含 `{"type":"trigger_check","checks":{"keyword":true,"new_contact":false}}`；
新联系人发送 hello 时两值对调。均不执行图中动作。原有省略限制的 DEMO 示例仍适用于新、老联系人。

| 节点 type | 参数 | 出边与完成行为 |
| --- | --- | --- |
| `send_message` | 非空 `text`。纯文本省略 `link`；需发送资源时写入 URL，显式 null 表示待补 | 0 或 1 条普通边。发出文案和已配置的链接后前进或结束 |
| `ask_question` | 非空 `text`、非空变量名 `save_as` | 0 或 1 条普通边。暂停等回复，写入变量后前进；无出边时也要收到回答才结束 |
| `condition` | 非空变量名 `variable`，可选 `match_mode` 为 `choice` 或 `exact` | 显式分支用 `equals` 保存匹配值，默认分支用 `default: true`。选择题支持按钮及含选项词的明确回复，`exact` 比较整条回复 |
| `assign_to_team` | 非空 `team`，可选 `assignee` | 记录接手团队和人员并执行后续节点。自动化路径正常结束时，最后一次指定的接待方加入当前对话 |
| `wait` | 正整数 `duration`，`unit` 为 `seconds`、`minutes` 或 `hours` | 0 或 1 条普通边。从进入节点开始推进本次试跑的虚拟时间，再前进或结束 |

分支标签按去首尾空白、忽略大小写检查重复，`"buyer"` 与 `" Buyer "` 会返回 error。多条默认边、普通节点有多条出边、非法时长、条件读取尚未赋值的变量也返回 error。缺少默认边时给出 warning。

选择题由一个 `ask_question` 直接连到读取其 `save_as` 的 `condition`。后端把显式分支标签放在 `current_question.options`，Vue 将每个标签显示为可直接发送的快捷回复。两种回答方式都向同一回复接口提交原文。对省略模式的旧草稿，这一直接问答结构也支持选择题，其余条件继续比较完整值。标识符等需要全文匹配的条件可以显式设为 `exact`，客户需自行输入。

选择题先匹配完整标签，再在句子中找完整的选项词或短语。单一明确选项可以分流，同时提到多个选项或带常见英文否定的选项会让客户重新选择。完全没有选项词的回复走配置的默认边，缺少默认边时停在未覆盖回答处。首条消息的关键词触发始终按整条消息匹配。

这种判定依赖字面标签，无法推断客户在谈论谁。例如 `My friend is a buyer` 也含有唯一的选项 `buyer`，会走买家分支。需要严格确认的规则可采用 `exact`。

以下是买卖分流草稿的示意。具体字段是本项目的设计选择。主管用步骤名称审阅，执行器用稳定的节点 ID 选路。

```json
{
  "trigger": {"type": "new_contact_message"},
  "entry": "ask_role",
  "nodes": [
    {"id": "ask_role", "type": "ask_question", "text": "Are you a buyer or a seller?", "save_as": "role"},
    {"id": "route", "type": "condition", "variable": "role", "match_mode": "choice"},
    {"id": "products", "type": "send_message", "text": "Browse our available cars here.", "resource_key": "product_url", "link": "https://www.carmax.com/cars"},
    {"id": "sales", "type": "assign_to_team", "team": "Sales", "assignee": "Alex Chen"},
    {"id": "guide", "type": "send_message", "text": "Here is our selling guide.", "resource_key": "seller_guide_url", "link": "https://www.carmax.com/sell-my-car"}
  ],
  "edges": [
    {"from": "ask_role", "to": "route"},
    {"from": "route", "equals": "buyer", "to": "products"},
    {"from": "products", "to": "sales"},
    {"from": "route", "equals": "seller", "to": "guide"}
  ]
}
```

下面是演示 B 的完整候选。`DEMO` 命中后立刻发送欢迎语，虚拟时间推进 10 分钟，然后停在产品问题等待客户回答。

```json
{
  "trigger": {"type": "keyword", "keyword": "DEMO"},
  "entry": "welcome",
  "nodes": [
    {"id": "welcome", "type": "send_message", "text": "Welcome!"},
    {"id": "delay", "type": "wait", "duration": 10, "unit": "minutes"},
    {"id": "product", "type": "ask_question", "text": "Which product would you like to see?", "save_as": "product_name"}
  ],
  "edges": [
    {"from": "welcome", "to": "delay"},
    {"from": "delay", "to": "product"}
  ]
}
```

**业务资料的来源。** 构建检查点保存主管的原文、澄清、修订指令和当前 `resources`。配置字段包括 `product_url`、`seller_guide_url`、`sales_team` 和 `sales_rep`。Agent 按需求决定是否加入发送链接和转接步骤。消息用 `link` 保存 URL，产品页与卖家指南还可用 `resource_key` 指明各自用途。校验器按当前配置核对标记过的资源及具名转接，并检查其余链接和接手对象的主管输入依据。语义上漏掉整个动作仍需通过审阅和试跑发现。

## 运行与失败处理

| 时机 | 后端行为与前端反馈 |
| --- | --- |
| 生成草稿 | 限制可用节点类型；解析错误通过工具反馈给模型，可在剩余轮数内重提。模型服务不可用时保留输入和已有候选，真实返回失败。 |
| 检查草稿 | 重复 ID、无效入口、悬空连线、必填动作参数缺失为 error，阻止试跑。无默认分支为 warning，允许试跑。英文解释遍历已检查的节点与边生成，可以定位到版本。 |
| 启动或重开 | 客户在试聊框发送首条消息时创建 run，按当前草稿检查触发条件。Restart 清空当前对话，下一条消息使用同一草稿开启新的 run。 |
| 等待回答 | ask_question 发出问题并暂停。选择题允许点选或输入一句话。歧义回复保留在聊天和回复记录中，待客户澄清后才使用确认的原话分流。 |
| 执行动作 | send_message 返回消息文案及独立的 link，Vue 将 HTTP(S) 资源显示为链接。assign_to_team 记录接手对象，wait 累加虚拟时间。轨迹记录节点 ID、选中分支、动作结果。 |
| 客户继续留言 | 无转接的路径正常走完后保持 completed。客户可向同一 run 连续发言，服务端将消息追加到 messages，记录 post_completion_message。问答变量、虚拟时间和已执行动作保持在自动化结束时的状态。 |
| 销售接待 | 有转接的路径正常结束时进入 handed_off，返回 handoff 的 team 与 assignee。系统加入提示和销售问候各出现一次。后续客户与销售消息只追加到当前 run 的对话和轨迹，复测仍只重放原触发事件和流程提问的回答。 |

另有显式的预置样例入口。GET /samples 列出示例，POST /samples/{sample_id}/load 创建 source 为 sample 的任务，复用同一校验器和运行器。在线生成失败时直接返回诊断。

## 最小接口与目录

| 建议接口 | 职责 |
| --- | --- |
| `POST /flows` | 接受英文需求和可选 `resources`，立即分配 `flow_id`。响应回显配置，同一任务可以尚无候选。 |
| `POST /flows/{flow_id}/clarifications` | 在 `needs_input` 接受 `{"question_id":"q1","answer":"20 minutes"}`。先原子保存答案、消费该问题、递增 input_version，再调用模型。重复或过期的问题 ID 返回 409，不写入答案。 |
| `POST /flows/{flow_id}/resume` | Continue building 发送空对象。在可恢复的 blocked 状态，以相同 flow_id、已保存事实、最近候选、工具结果继续；保留 input_version，无需重发答案。并发恢复只领取一次，其余返回 409。 |
| `POST /flows/{flow_id}/changes` | 在 ready 状态接受主管指令，例如 `{"base_revision":2,"source_run_id":"run-7","instruction":"Route all other answers to Support."}`。核对当前版本及所引试跑（如有）属于同一版本，过期返回 409。保存指令并递增 input_version，按原事实修订候选，返回构建响应。 |
| `POST /flows/{flow_id}/runs` | 试聊框首次发送时提交 `{"revision":1,"event":{"message":"Hi","is_new_contact":true}}`。message 须为非空文本。只接受当前 ready 版本。返回 run_id、status、messages、trace。 |
| `POST /runs/{run_id}/replies` | `waiting_reply` 消费当前问题的客户回答，`completed` 追加客户留言，`handed_off` 接受双方聊天。`speaker` 默认为 `customer`，销售发送 `{"message":"Which model caught your eye?","speaker":"sales"}`。销售署名由服务端读取本次转接对象。 |

修订接口的可选 `resources` 表示一份完整的新配置。省略该字段会沿用当前配置，传入空对象会清空结构化配置。新版本需重新通过工具校验，已开聊的 run 继续使用原图和原接待人。

首条消息未命中时 run 返回 `not_triggered`，再次发送会创建新的试跑。命中后可进入 `waiting_reply`、`handed_off`、`completed` 或 `stopped`。客户对流程问题的回答可写入变量，销售接待期间的聊天保留在消息记录中。

若条件分支未覆盖回答，stopped 的轨迹保留 `{"type":"unmatched_answer","node_id":"route","answer":"not sure"}`。界面用此 run 发起 changes，由主管选择或填写兜底规则。修订完成后，复测用旧 run 的首条事件和客户原始回复依次驱动**新的 run**。每次在对应提问处提交；若新图在重放中提出不同问题，则暂停让主管作答。旧 run 始终绑定旧版本。Start 和 Reply 均返回本次运行的完整消息及轨迹快照，Vue 用快照替换当前运行视图。

### 两种澄清响应

假设主管要求向新联系人发送指南，但尚未给出链接。模型可能在两个不同时间点提出同一个问题。回复绑定 flow_id 和 question_id；后台用当前诊断关联问题节点，无法唯一关联时 node_id 为 null。

**首次检查前发现缺项**。页面直接显示提问，草稿区保持空态。

```json
{
  "flow_id": "build-a", "status": "needs_input", "revision": null, "flow": null,
  "input_version": 1, "checked_input_version": null, "answers": [],
  "question": {"question_id":"q1","fields":["guide_url"],"text":"Which guide URL should new contacts receive?","node_id":null},
  "issues": [], "explanation": null,
  "events": [{"seq": 1, "tool": "ask_user", "revision": null}]
}
```

**候选检查后发现缺项**。页面能高亮 guide 节点，主管可以审阅这个候选，但还不能试跑。

```json
{
  "flow_id": "build-b", "status": "needs_input", "revision": 1,
  "flow": {
    "trigger": {"type": "new_contact_message"}, "entry": "guide",
    "nodes": [{"id": "guide", "type": "send_message", "text": "Here is our guide.", "link": null}],
    "edges": []
  },
  "input_version": 1, "checked_input_version": 1, "answers": [],
  "question": {"question_id":"q1","fields":["guide_url"],"text":"Which guide URL should new contacts receive?","node_id":"guide"},
  "issues": [{"code": "MISSING_RESOURCE", "severity": "error", "node_id": "guide", "message": "Supply the guide URL."}],
  "explanation": null,
  "events": [
    {"seq": 1, "tool": "check_flow", "revision": 1, "issue_codes": ["MISSING_RESOURCE"]},
    {"seq": 2, "tool": "ask_user", "revision": 1}
  ]
}
```

**任务版本与恢复。** input_version 从 1 开始，每次接受主管的新事实或修订指令递增一次，同时将原候选标为待复检。每个 check_flow 都创建递增的 revision，并将检查时的 input_version 存为该候选的 checked_input_version。只有通过最新事实检查并 finish 的版本能启动新试跑。旧 run 可继续按原快照执行；重检验证数据与版本，语义正确性还要用解释和执行验收。

缺资料时返回 needs_input、已保存的主管答案和新问题。answers 数组逐条保留 question_id 和 answer。模型超时或用尽预算时，blocked 响应携带已有候选、已保存答案、最后工具结果，以及例如 `{"reason":"MODEL_TIMEOUT","can_resume":true}` 的 recovery 字段。界面据此恢复主管刚才的进度。若 Continue building 时再次超时，仍保留同一检查点。

例如以下是第二个答案已保存、模型还没检查新图就超时时的关键响应字段（节选）。前端继续构建时向该任务的 resume 端点发送 `{}`。恢复后若模型先尝试 finish(1)，后端返回 STALE_INPUT；新检查会产生 revision 2，checked_input_version 应为 3。

```json
{
  "flow_id": "build-demo", "status": "blocked", "revision": 1,
  "input_version": 3, "checked_input_version": 1, "question": null,
  "answers": [
    {"question_id":"q1","answer":"20 minutes"},
    {"question_id":"q2","answer":"https://example.com/guide"}
  ],
  "recovery": {"reason":"MODEL_TIMEOUT","can_resume":true}
}
```

## 后端模块

### 按业务职责定位改动

| 职责 | 当前代码入口 | 扩展时由谁负责 |
| --- | --- | --- |
| 工作台交互 | [App.vue](../frontend/src/App.vue)、[草稿审阅](../frontend/src/components/FlowReview.vue)、[试跑面板](../frontend/src/components/Simulator.vue) | 展示受众、选中分支和修订前后的结果；复测沿用客户原话。命中与否取自后端轨迹。 |
| HTTP 与应用组装 | [main.py](../backend/app/main.py)、[api.py](../backend/app/api.py)、[HTTP 模型](../backend/app/schemas/api.py) | 校验请求，检查构建/试跑状态、版本冲突，向工作台返回快照。线上渠道事件应通过适配层转换为同类输入。 |
| 构建 Agent | [构建编排](../backend/app/builder/orchestrator.py)、[工具执行](../backend/app/builder/tools.py)、[提示词](../backend/app/prompts/builder.py)、[网关](../backend/app/llm/gateway.py) | 从主管需求和经确认的业务事实生成或修订候选；工具调用、澄清、恢复和模型供应商变化在这一层处理。 |
| Flow 领域规则 | [节点与触发器](../backend/app/schemas/flow.py)、[图校验与解释](../backend/app/flow.py) | 定义受众及兜底边的语义、允许的参数和资源来源。新增受众或知识引用时，这里定义其对旧图的解释，并向 Agent 暴露一致的 schema。 |
| 确定性执行 | [模拟器](../backend/app/simulator.py) | 输入固定版本、联系人属性和消息，输出命中条件、分支及动作轨迹。线上渠道可复用判断语义，实际投递与转接由渠道适配层执行。 |
| 状态与版本 | [Workspace](../backend/app/state.py) | 当前保存进程内构建与 run 索引，每次试跑冻结图快照。上线扩展负责持久化版本、活跃会话与发布/回滚指针。 |

**后续扩展边界。** 渠道接入负责识别租户和联系人、去重、恢复活跃会话，并将来源可追溯的客户属性交给执行器。知识管理负责记录内容版本、受影响的 flow/node、撤回状态和可用替代内容。发布环节把经批准的 Flow 和知识版本绑定在一起。触发前先恢复等待中的会话；发送前检查该知识版本是否被撤回。这些为线上设计，实施顺序、接手责任与验收场景见[上线待办](TODO.md)。

### 现有实现目录

后端有两条业务链。构建链把主管需求变成有版本的候选图，需要调用模型且可以暂停等待澄清。试跑链从已审阅的图开始，只推进当前客户会话。两条链共享 Flow 契约，分别维护构建记录和试跑轨迹。实现入口见下列目录。

```text
wati-automation/
  frontend/                   Vue 3 + Vite
  backend/
    app/
      main.py                 create_app，组装配置、模型网关和内存状态，挂载路由
      api.py                  构建、恢复、修订与试跑的路由，请求状态检查和 HTTP 错误映射
      schemas/
        api.py                HTTP 请求、构建响应与字段约束
        flow.py               触发器、节点、边和 Flow 的 Pydantic 模型及 JSON Schema
        tools.py              Agent 的三个工具及参数，check_flow 引用 Flow 契约
      prompts/builder.py      英文系统提示词，按来源组装主管输入、试跑观察与检查点
      llm/gateway.py          调用模型 SDK，把单次响应转换为带调用 ID 的工具动作
      builder/
        orchestrator.py       推进构建循环，控制轮数与超时，记录并回传工具结果
        tools.py              执行 check_flow、ask_user、finish，更新任务状态
      flow.py                 检查图结构、分支和值的来源，生成英文解释
      simulator.py            start/reply，执行节点并产生消息与运行轨迹
      samples.py              可显式加载的演示需求与示例流程
      state.py                Workspace 的构建任务与运行快照索引
    tests/                    流程规则、构建循环、模拟执行和 HTTP 契约用例
  docs/
```

应用启动时，`main.py` 创建状态容器和模型网关。路由使用 `schemas/api.py` 读取请求，按用途调用构建器或模拟器。找不到任务和重复提交澄清分别在路由层映射为 404 和 409。

每轮构建从 `prompts/builder.py` 取得初始消息，从 `schemas/tools.py` 取得工具定义。`llm/gateway.py` 将消息和工具定义交给 SDK，再把调用 ID、名称和原始参数返回给编排器。编排器控制超时和轮数，按同一调用 ID 将执行结果送回模型。测试通过 `create_app(gateway=…)` 注入可控网关。

`builder/tools.py` 是模型可调用的三个动作的执行边界。`check_flow` 委托 `flow.py` 检查并登记候选版本；`finish` 核实候选版本、输入版本与阻塞项后才提交。校验器和模拟器共用分支值的规范化规则，保证校验认为等价的两个输入在执行时也等价。`simulator.py` 只读取已就绪的图、模拟事件和运行状态，直接用固定 JSON 就能测试。

### 与 CI Assistant 的对照

对照来源是本地同级项目 `ci-assistant-platform`。下列路径相对该项目根目录，便于回到代码核对。

| CI Assistant 中的实际做法 | Wati 中的取舍及原因 |
| --- | --- |
| 主包 `ci_assistant/main.py` 用 `create_app` 组装依赖；`ci_assistant/api/diagnoses.py` 的日志诊断入口保存任务并分派，`ci_assistant/workers/diagnosis_tasks.py` 再组装编排器 | 沿用应用组装入口和独立业务编排。Wati 首版在一次 HTTP 请求内完成有限轮构建并返回状态；澄清、恢复和主管修订均通过后续请求继续。单进程本地演示用内存索引即可，省去队列、数据库和轮询。 |
| 主包 `ci_assistant/diagnosis/orchestrator.py` 通过注入的 `DiagnosisGateway` 调用模型，将结果和 trace 一同返回；`ci_assistant/tests/test_orchestrator.py` 用替身覆盖模型超时 | Wati 网关只负责取得下一次工具调用。编排器负责预算、状态迁移和工具反馈；超时保留候选并返回 blocked。真实工具事件用于解释失败和验证修订。 |
| 主包诊断按条件收集工具上下文再调用模型。旧兼容包 `ci_analysis_demo/services/llm_service.py` 还演示了让模型选工具、执行后把结果带回下一次调用 | Wati 借用后一个反馈方式，允许模型读取真实诊断后选择修图、追问或完成。三个工具足以采用显式分派。检索、关键词离线诊断和多 CI 平台连接属于参考项目的业务需求。 |

### 请求如何经过这些模块

| 正常入口 | 后端调用和状态归属 | 结束条件 |
| --- | --- | --- |
| **Generate / Clarify / Resume / Change** | API 按 flow_id 创建或取回构建任务 → 编排器从 prompts 取得带检查点的消息 → 网关请求一个动作 → builder/tools 校验参数并执行 → 编排器按调用 ID 回传结果 | ask_user 保存待答问题，合法 finish 提交 ready 版本，超时或超预算则保存 blocked 状态及已有进度。 |
| **Start / Reply** | API 核对 flow_id 与 ready revision → 创建新的 SimulationRun，绑定该版本快照 → simulator 从 trigger 进入图；收到 Reply 时根据 run_id 找到当前问题，写变量，再按边推进 | 到提问处返回 waiting_reply；无后继正常完成；未命中触发或分支则返回相应状态。每个 run 独享变量、对话和虚拟时间。 |

**状态与一致性**。构建任务存原需求、已接收答案与修订指令、待答问题、输入与候选版本、issues、工具事件和调用预算；运行会话存当前节点、变量、虚拟时间、消息与节点轨迹。内存容器按 flow_id 和 run_id 分开索引，随服务进程重启清空。按 question_id 串行写入答案并更新版本，再等待模型。超时保留事实和最近工具结果，resume 从该位置继续，已消费的问题 ID 始终返回 409。运行器一次推进到下个等待点后一起提交状态和轨迹，避免出现“已转接但没有对应轨迹”。首版采用单进程，同一会话串行推进。

### 按依赖顺序实现与验证

1. **先验证模拟器。** 取上文 DEMO 固定图，直接调用 start 和 reply。hello 不触发，DEMO 会推进十分钟并停在问题；重开后运行 ID 和变量独立。这里无需账户、模型或网络。
2. **再接构建工具。** 给编排器注入测试网关，让它首轮提交悬空边，下一轮读取真实 issue 并修订，最后提交当前版本。另测缺链接时暂停澄清、同一问题重复提交、模型超时后保留候选。这样可定位是图校验出错，还是反馈没回到模型。
3. **最后联调真实模型与 Vue。** 更换为真实网关，用陌生英文需求走一遍生成、补充、恢复、试跑和规则修订，核对构建事件、版本与实际客户轨迹。行为标准沿用 [MVP 场景](MVP.md)和[意图提取用例](INTENT_PROMPT.md)。
