# Wati Automation Builder Copilot 接手指引

## 先认识两位用户

营销主管在构建区描述一条客服规则，审阅流程，必要时补充链接等业务事实。随后她在试聊区扮演个人客户，检查同一草稿对不同回答的处理方式。建议先读[产品需求](PRD.md)，再从 [MVP](MVP.md) 选一个要验证的客户行为。

工作台从 [App.vue](../frontend/src/App.vue) 发起构建。后端由 [app.main](../backend/app/main.py) 组装模型网关与内存状态，[API 路由](../backend/app/api.py) 接收构建、补充、恢复、修订以及试跑请求。启动命令见[项目首页](../README.md)。

## 顺着一条需求定位

1. **主管制定规则**。英文需求进入构建任务，Agent 选择工具生成候选、检查流程，或询问缺失信息。首次检查前也能提问，此时只有构建 ID，没有候选版本。主管的补充回答属于该构建任务。[意图提取与工具提示词](INTENT_PROMPT.md)
2. **主管审阅草稿**。主管可分次补资料。超时后从同一任务恢复，答案和最近候选继续可用。只有按当前 input_version 检查通过的最新候选能完成提交。排查时先核对已保存的答案、检查版本和问题码。[架构与响应示例](ARCHITECTURE.md)
3. **客户试跑**。首条消息匹配触发器后，模拟器运行到提问处；客户的下一条回复才进入分支。Restart 沿用审阅版本，从新的模拟事件开始，清空上次回答和虚拟时间。排查路由问题时，对照草稿、首条事件、客户回复和执行轨迹。[模拟验收场景](MVP.md)

## 修改目标与回归入口

| 想改什么 | 先读哪份契约 | 实现后优先复验什么 |
|---|---|---|
| 英文需求的理解、动作顺序和延时 | [意图提取](INTENT_PROMPT.md) | 把延时从 tour 分支改到 callback，检查两条客户轨迹随之改变。 |
| 节点、校验或 Agent 退出条件 | [架构](ARCHITECTURE.md) | 悬空边能定位；有阻塞问题的版本不能提交；未检查就澄清时能通过构建 ID 继续。 |
| 模拟器的触发与选路 | [架构](ARCHITECTURE.md)、[MVP](MVP.md) | 用 hello 与 DEMO 检查关键词；换客户回答时复用同一草稿，只有 wait 所在路径推进虚拟时间。 |
| Vue 的审阅、澄清和试聊交互 | [产品需求](PRD.md) | 没有候选时也能提交主管补充；只在 ready 后可试跑；Restart 后看不到上次客户的答案。 |

## 从现象定位实现与测试

- 改模型如何理解需求，先查看运行时提示词和传给模型的检查点。模型产生意外候选时，在同一构建里对照工具调用、校验反馈和版本。[构建提示词](../backend/app/prompts/builder.py) · [工具循环](../backend/app/builder/orchestrator.py) · [构建回归](../backend/tests/test_builder.py)
- 改节点或工具的参数时，先看模型可见的契约。候选图在工具执行时接受结构、连通性和业务来源检查。[Flow 模型](../backend/app/schemas/flow.py) · [工具定义](../backend/app/schemas/tools.py) · [工具执行](../backend/app/builder/tools.py) · [图校验](../backend/app/flow.py)
- 改前端提交的字段或构建响应时，对照路由使用的请求和响应模型。[HTTP 模型](../backend/app/schemas/api.py) · [API 路由](../backend/app/api.py)
- 主管补充资料后的版本不对，或恢复时答案丢失，从 [API 的澄清和恢复入口](../backend/app/api.py)跟到[任务状态](../backend/app/state.py)，用[接口回归](../backend/tests/test_api.py)验证。
- 客户走错分支，先固定同一 revision、首条事件与回复，对照[模拟器](../backend/app/simulator.py)的 trigger_check 和 branch_taken。前端复测只负责重放已保存的输入，相关逻辑见[重放函数](../frontend/src/flow.js)。
- 检查卖家收完资料后能否留言时，在同一试跑连发两条消息，确认消息和 post_completion_message 轨迹对应。查看草稿说明或请求修订时，从 Steps 上方的 Review details 展开。[草稿审阅](../frontend/src/components/FlowReview.vue) · [试聊界面](../frontend/src/components/Simulator.vue)
- 若模型服务不可达，在页面 Build log 查看停止原因，再核对网关配置。排查试跑时可以直接加载预置样例。[模型网关](../backend/app/llm/gateway.py)

第一次运行可加载 Buyer or seller，以新客户身份发送 `Hi`，回答 `i am a buyer`，检查产品链接出现在销售加入之前，再用 **Send as** 在同一窗口来回发言。要替换公司的地址和人员，生成前打开 **Business details**，或在已就绪草稿中打开 **Request a change**。结构化资料由 [BusinessDetails.vue](../frontend/src/components/BusinessDetails.vue) 收集，后端把它随构建保存并交给校验工具。要验证关键词和虚拟等待，可加载 Timed welcome，分别用 `Hi` 和 `DEMO` 开场。[开发与验证说明](DEVELOPMENT.md)
