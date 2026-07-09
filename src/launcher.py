"""
启动器界面模块
提供应用入口窗口，包含"对话"按钮启动聊天窗口。

设计原则：
- 纯 UI 层，不包含任何业务逻辑
- 通过依赖注入接收业务层实例
- 仅负责窗口展示和用户交互
"""

import logging

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .chat_window import ChatWindow
from .exapi_client import ExAPIClient
from .llm_client import BaseLLMClient

logger = logging.getLogger(__name__)


class Launcher(QWidget):
    """
    启动器窗口。

    显示一个居中的大按钮"💬 对话"，点击后打开聊天窗口。
    关闭行为：隐藏窗口而非退出应用。
    """

    def __init__(self, llm_client: BaseLLMClient, exapi_client: ExAPIClient):
        """
        初始化启动器窗口。

        Args:
            llm_client: LLM 客户端实例（依赖注入）
            exapi_client: ExAPI 客户端实例（依赖注入）
        """
        super().__init__()
        self._llm_client = llm_client
        self._exapi_client = exapi_client
        self._chat_window: ChatWindow | None = None
        self._init_ui()

    def _init_ui(self) -> None:
        """初始化界面布局和样式。"""
        # 窗口基本属性
        self.setWindowTitle("桌宠助手")
        self.setFixedSize(300, 200)
        self._center_on_screen()

        # 全局 QSS 样式
        self.setStyleSheet("""
            QWidget {
                background-color: #F5F5F5;
            }
        """)

        # 主布局：垂直居中一个大按钮
        layout = QVBoxLayout()
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setContentsMargins(20, 20, 20, 20)

        # "对话"按钮
        self._chat_btn = QPushButton("💬 对话")
        self._chat_btn.setFixedSize(200, 80)
        self._chat_btn.setStyleSheet("""
            QPushButton {
                background-color: #07C160;
                color: #FFFFFF;
                border: none;
                border-radius: 16px;
                font-size: 20pt;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #06AD56;
            }
            QPushButton:pressed {
                background-color: #059048;
            }
        """)
        self._chat_btn.clicked.connect(self._on_chat_clicked)

        layout.addWidget(self._chat_btn)

        # 退出按钮
        quit_btn = QPushButton("退出")
        quit_btn.setFixedSize(200, 36)
        quit_btn.setStyleSheet("""
            QPushButton {
                background-color: transparent;
                color: #CC4444;
                border: 1px solid #DDD;
                border-radius: 8px;
                font-size: 12pt;
            }
            QPushButton:hover {
                background-color: #FFEBEE;
                border-color: #CC4444;
            }
            QPushButton:pressed {
                background-color: #FFCDD2;
            }
        """)
        quit_btn.clicked.connect(self._on_quit_clicked)
        layout.addWidget(quit_btn)
        self.setLayout(layout)

    def _center_on_screen(self) -> None:
        """将窗口移动到屏幕中央。"""
        screen = self.screen()
        if screen:
            screen_geometry = screen.availableGeometry()
            x = (screen_geometry.width() - self.width()) // 2
            y = (screen_geometry.height() - self.height()) // 2
            self.move(x, y)

    def _on_chat_clicked(self) -> None:
        """
        点击"对话"按钮的处理逻辑。

        创建或显示聊天窗口，通过依赖注入传入业务层实例。
        """
        if self._chat_window is None:
            logger.info("创建聊天窗口")
            self._chat_window = ChatWindow(self._llm_client, self._exapi_client)

        self._chat_window.show()
        self._chat_window.raise_()
        self._chat_window.activateWindow()
        logger.info("聊天窗口已打开")

    def closeEvent(self, event) -> None:
        """
        重写关闭事件：隐藏窗口而非退出应用。

        聊天窗口可独立于启动器存在，关闭启动器不退出整个应用。
        """
        event.ignore()
        self.hide()
        logger.debug("启动器窗口已隐藏")

    def _on_quit_clicked(self) -> None:
        """退出按钮点击处理：退出整个应用。"""
        logger.info("用户通过启动器退出应用")
        self.hide()
        QApplication.instance().quit()
