"""
程序入口模块
负责组装各模块、初始化组件、启动应用。

架构流程：
1. 加载配置（.env）
2. 创建 LLM 客户端（工厂模式）
3. 创建 ExAPI 连接器
4. 创建记忆库（注入到 LLM 客户端）
5. 使用 qasync 整合 Qt + asyncio 事件循环
6. 异步连接 ExAPI（失败不阻塞）
7. 创建并显示启动器窗口（依赖注入）
8. 进入 Qt 事件循环
"""

import asyncio
import logging
import os
import sys

# 必须在导入 qasync 之前设置，强制使用 PySide6
os.environ["QT_API"] = "pyside6"

import qasync
from PySide6.QtWidgets import QApplication

from .config import load_config
from .exapi_client import ExAPIClient
from .llm_client import create_llm_client
from .launcher import Launcher
from .memory_store import create_memory_store
from .tray import Tray


def setup_logging() -> None:
    """配置日志系统。"""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    # 降低第三方库的日志级别
    logging.getLogger("websockets").setLevel(logging.WARNING)
    logging.getLogger("openai").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)


def main() -> None:
    """应用程序主入口。"""
    setup_logging()
    logger = logging.getLogger(__name__)
    logger.info("=" * 50)
    logger.info("Live2DViewerEX 桌宠 AI 聊天助手 启动中...")
    logger.info("=" * 50)

    # 1. 加载配置
    logger.info("📋 加载配置...")
    config = load_config()

    # 2. 创建 LLM 客户端（工厂模式，通过 MODEL_TYPE 决定后端）
    logger.info(f"🤖 创建 LLM 客户端（类型：{config.model_type}）...")
    llm_client = create_llm_client(config.model_type, config)

    # 3. 创建记忆库并注入到 LLM 客户端
    logger.info(f"🧠 创建记忆库（类型：{config.memory_type}）...")
    memory_store = create_memory_store(config.memory_type, config)
    llm_client.memory = memory_store

    # 4. 创建 ExAPI 连接器
    logger.info(f"🔌 创建 ExAPI 连接器（URI：{config.exapi_uri}）...")
    exapi_client = ExAPIClient(
        uri=config.exapi_uri,
        model_path=config.resolve_lpk_path(),
        path=config.exapi_path,
    )

    # 5. 创建 Qt 应用
    app = QApplication(sys.argv)
    app.setApplicationName("桌宠助手")
    app.setOrganizationName("DesktopPet")

    # 6. 使用 qasync 整合 Qt + asyncio 事件循环
    #    asyncio 事件循环直接运行在 Qt 主线程中，无需跨线程调度
    loop = qasync.QEventLoop(app)
    asyncio.set_event_loop(loop)

    with loop:
        # 7. 异步连接 ExAPI（失败不阻塞）
        logger.info("🔗 尝试连接 ExAPI...")
        loop.run_until_complete(exapi_client.connect())

        # 8. 创建启动器窗口（依赖注入：UI 层接收业务层实例）
        logger.info("🪟 创建启动器窗口...")
        launcher = Launcher(llm_client, exapi_client)
        launcher.show()

        # 9. 创建系统托盘
        logger.info("📌 创建系统托盘...")
        tray = Tray(app)
        # 托盘信号连接：显示启动器 / 显示聊天
        tray.show_launcher.connect(launcher.show)
        tray.show_launcher.connect(launcher.raise_)
        tray.show_chat.connect(launcher._on_chat_clicked)

        logger.info("✅ 应用启动完成，托盘已就绪")
        logger.info("   右键托盘图标可退出应用")

        # 10. 进入 Qt 事件循环
        loop.run_forever()

    # 10. 清理
    loop.run_until_complete(exapi_client.disconnect())
    logger.info("应用已退出")


if __name__ == "__main__":
    main()
