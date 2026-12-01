"""集中组装模型网关、内存状态与构建/试跑接口。

Wire the model gateway and in-memory workspace into the build and simulation endpoints.
"""

from fastapi import FastAPI

from .api import router
from .llm.gateway import ModelGateway
from .state import Workspace


def create_app(gateway=None) -> FastAPI:
    """创建独立工作台；测试可注入确定返回工具调用的网关。

    Give each application its own workspace. Tests can inject a gateway that returns scripted
    tool calls.
    """
    application = FastAPI(title="Wati Automation Builder Copilot")
    application.state.workspace = Workspace()
    application.state.gateway = gateway if gateway is not None else ModelGateway()
    application.include_router(router)
    return application


app = create_app()
