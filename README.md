# Wati Automation Builder Copilot

这个 Demo 面向配置客户对话规则的营销或客服主管。主管用英文描述规则，例如“新客户发来消息时，问对方是买家还是卖家；买家转给销售，卖家收到指南”。设计目标是让主管审阅生成的流程，补齐缺失信息，再扮演两位客户分别试跑同一份草稿。

实现采用 Vue 3 + Vite、FastAPI + Pydantic。每份草稿都有版本；主管可以根据模拟客户未命中的回答修订规则，再用原输入复测。构建任务与试跑记录保存在单进程内存中，重启后清空。

## 项目结构

```text
wati-automation/
├── frontend/             Vue 3 + Vite 工作台
│   ├── src/              页面入口、API 请求和试跑重放逻辑
│   │   └── components/   业务资料表单、流程审阅和客户试聊组件
│   └── tests/            客户对话与重放测试
├── backend/              FastAPI 服务
│   ├── app/
│   │   ├── api.py        构建、澄清、修订和试跑的 HTTP 接口
│   │   ├── builder/      Agent 工具循环，负责检查草稿、追问和提交版本
│   │   ├── prompts/      构建 Agent 使用的英文提示词和上下文
│   │   ├── llm/          模型服务调用与工具响应解析
│   │   ├── schemas/      请求、流程节点和工具参数的 Pydantic 模型
│   │   ├── flow.py       校验流程图并生成英文步骤说明
│   │   └── simulator.py  按固定版本执行触发判断、分支、虚拟等待和转接
│   └── tests/            接口、构建 Agent、流程校验和模拟器测试
├── docs/                 中文项目文档，涵盖需求、架构、验收和开发指南
├── en_docs/              英文项目文档
└── output/               演示交付物
    ├── pdf/              中英文项目说明 PDF
    └── video/            产品演示录屏
```

[中文文档导航](docs/PROJECT_ONBOARDING.md) · [English documentation](en_docs/PROJECT_ONBOARDING.md)

[中文项目说明（PDF）](output/pdf/Wati-Automation-Builder-Writeup.zh-CN.pdf) · [English project write-up (PDF)](output/pdf/Wati-Automation-Builder-Writeup.en.pdf) · [演示录屏](output/video/Wati-Automation-Builder-Demo.mp4)

## 本地运行

在项目根目录打开两个终端。开发环境使用 Python 3.10 和 Node.js 24。首个终端运行后端：

```sh
cd backend
python3.10 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

另一个终端启动界面：

```sh
cd frontend
npm ci
npm run dev
```

打开 Vite 打印的本地地址，**Sample library** 默认展开，直接选择 **Buyer or seller → Load sample**。在 **Test as a customer** 勾选 **New contact** 并发送 `Hi`。收到身份问题后，点击 `buyer` 或输入 `I am a buyer`，会先收到可点击的车辆目录，再看到 Sales 的 Alex Chen 加入当前对话。通过 **Send as** 可以切换双方身份发言。点击 **Restart** 后重试卖家路径，回答 `I'm a seller.` 会收到卖车指南，随后还可以在 **Customer message** 连续发送问题，保留在这段聊天里。

**配置自己的流程**时，点击 **Contact routing**，在 **Business details** 填写公司的产品页、卖家指南、销售团队和接手人的显示名，再点击 **Generate flow**。草稿就绪后，展开 Steps 上方的 **Review details** 可查看英文说明和校验详情，或通过 **Request a change** 修改资料并生成新版本。样例链接分别打开 CarMax 的公开车源和卖车说明，Alex 是虚构的演示人员。试聊中的问候由引擎生成，后续销售回复由演示者输入。[车源目录](https://www.carmax.com/cars) · [卖车说明](https://www.carmax.com/sell-my-car)

**使用 AI 构建或修订**需要在启动后端前设置环境变量 `LLM_API_KEY`。可用 `LLM_MODEL` 选择支持工具调用的模型，用 `LLM_API_URL` 指定兼容服务的 API 基址。启动后，在页面输入英文需求，例如：

> Only when a new contact texts DEMO, send our guide later.

主管可以分次回复时长和链接，查看英文解释和 JSON 后试跑。另一条可以直接使用的需求：

> When a new contact messages us, ask if they are a buyer or a seller. Send buyers our product page, then connect them with our sales representative. Send sellers our selling guide.

测试入口为后端目录的 `.venv/bin/python -m pytest -q`、前端目录的 `npm test` 和 `npm run build`。端口覆盖、模型配置与自检范围见[开发指南](docs/DEVELOPMENT.md)。

## 从哪里开始

| 想了解什么 | 阅读入口 |
|---|---|
| 谁在创建流程，谁在试聊 | [产品需求与用户旅程](docs/PRD.md) |
| 4–8 小时内要交付什么，怎样判断通过 | [MVP 与演示验收](docs/MVP.md) |
| Agent 如何修订草稿，引擎如何执行分支 | [架构与 Flow JSON 契约](docs/ARCHITECTURE.md) |
| 英文需求如何表达触发器、条件、动作与时间 | [意图提取提示词和行为用例](docs/INTENT_PROMPT.md) |
| 怎样维护兜底、更新知识，以及上线后接住新老客户 | [后续开发与上线 TODO](docs/TODO.md) |

开发者从[项目接手指引](docs/PROJECT_ONBOARDING.md)定位要修改的设计和回归场景。使用 AI 工具参与开发时，请先读[项目协作约定](AGENTS.md)。
