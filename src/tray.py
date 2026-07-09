"""
系统托盘模块
提供托盘图标、右键菜单和退出功能。

设计原则：
- 纯 UI 层，不依赖业务层
- 通过 QApplication.quit() 退出应用
- 通过信号通知主窗口操作
"""

import logging

from PySide6.QtCore import Signal
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

logger = logging.getLogger(__name__)


class Tray(QSystemTrayIcon):
    """
    系统托盘图标。

    右键菜单：
    - 显示启动器
    - 显示聊天窗口
    - 退出
    双击托盘图标：显示聊天窗口
    """

    show_launcher = Signal()
    show_chat = Signal()

    def __init__(self, app: QApplication):
        """
        初始化系统托盘。

        Args:
            app: QApplication 实例（用于退出）
        """
        super().__init__()
        self._app = app

        # 使用系统默认图标作为托盘图标
        icon = app.style().standardIcon(app.style().StandardPixmap.SP_ComputerIcon)
        self.setIcon(icon)
        self.setToolTip("桌宠助手 - 右键打开菜单")

        # 右键菜单
        self._menu = QMenu()

        show_launcher_action = QAction("显示启动器", self._menu)
        show_launcher_action.triggered.connect(self.show_launcher.emit)
        self._menu.addAction(show_launcher_action)

        show_chat_action = QAction("显示聊天", self._menu)
        show_chat_action.triggered.connect(self.show_chat.emit)
        self._menu.addAction(show_chat_action)

        self._menu.addSeparator()

        quit_action = QAction("退出", self._menu)
        quit_action.triggered.connect(self._on_quit)
        self._menu.addAction(quit_action)

        self.setContextMenu(self._menu)

        # 双击托盘图标 → 显示聊天
        self.activated.connect(self._on_activated)

        self.show()
        logger.info("系统托盘已启动")

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        """托盘图标激活事件：双击显示聊天窗口。"""
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.show_chat.emit()

    def _on_quit(self) -> None:
        """退出应用。"""
        logger.info("用户通过托盘菜单退出应用")
        self.hide()
        self._app.quit()
