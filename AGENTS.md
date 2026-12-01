# wati-automation 开发协作约定

本项目遵循 ADOS 工程宪章。工程标准来源为 `amo-engineering-standard` 的 `standards/general-engineering.md`、`standards/docstrings-and-comments.md` 和 `standards/documentation.md`。
本文件约束参与开发的人和工具；产品中构建 Agent 使用的英文提示词见[意图提取设计](docs/INTENT_PROMPT.md)。

## 修改边界

- 开工前从[接手指引](docs/PROJECT_ONBOARDING.md)定位现有设计，按 [MVP 验收用例](docs/MVP.md)界定改动。优先选择可读、可单独验证的最小修改；按领域就近组织共用函数，出现实际复用需求后再抽象。
- `frontend/` 承载 Vue 界面；`backend/` 承载模型工具调用、流程校验和确定性试跑。选路、重开和虚拟等待由后端维护。模型密钥只由后端配置。
- 草稿解释、校验和试跑共用同一版 Flow JSON。接口、字段或节点语义发生变化时，检查已有调用方和草稿的兼容性，同步[架构契约](docs/ARCHITECTURE.md)和受影响的验收用例。

## 提交前核对

- 前后端源码和测试中的代码注释都提供中英两版，中文在前，英文在后。Python 文档字符串将两种语言分段书写，普通注释使用相邻两行。
- Python 公共和私有函数都应有双语 Docstring，说明在业务链路中的实际作用。描述编排函数时说明关键顺序、失败处理或副作用。中文段落以 20～150 字符作为 ADOS Review 参考，优先保证语义完整。
- 按改动验证对应行为。改分支规则时覆盖命中与未命中；改提示词时对照原文与实际执行轨迹；改澄清时覆盖已有或尚无候选两种状态。区分模型替身、真实调用和待执行用例。
- 运行、测试、配置或入口变化时更新[开发指南](docs/DEVELOPMENT.md)与[接手指引](docs/PROJECT_ONBOARDING.md)。记录实际运行的命令、结果及尚待验证的行为。
