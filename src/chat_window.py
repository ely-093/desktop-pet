"""
聊天窗口界面模块
提供用户与桌宠 AI 聊天的界面，包含消息展示区、输入区和控制按钮。

设计原则：
- 纯 UI 层，不包含任何业务逻辑
- 通过依赖注入接收 LLM 和 ExAPI 客户端
- 使用 PySide6 Signal 将用户操作传递给业务层
- LLM 调用在后台线程执行，不阻塞 UI
- ExAPI 调用通过 qasync 异步执行
"""

import asyncio
import logging
from datetime import datetime

import qasync
from PySide6.QtCore import Qt, QThread, Signal, Slot
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .exapi_client import ExAPIClient
from .llm_client import BaseLLMClient

logger = logging.getLogger(__name__)


class LLMChatWorker(QThread):
    """
    后台线程工作器，用于执行同步阻塞的 LLM chat() 调用。

    避免在 UI 线程中直接调用 chat() 导致界面冻结。
    完成后通过 Signal 将结果传回主线程。
    """

    # 信号：携带 AI 回复文本
    finished = Signal(str)
    # 信号：携带错误信息
    error = Signal(str)

    def __init__(self, llm_client: BaseLLMClient, user_message: str):
        """
        初始化工作器。

        Args:
            llm_client: LLM 客户端实例
            user_message: 用户消息文本
        """
        super().__init__()
        self._llm_client = llm_client
        self._user_message = user_message

    def run(self) -> None:
        """
        在线程中执行 LLM 调用。

        该方法运行在独立线程中，不能直接操作 UI。
        """
        try:
            logger.debug(f"后台线程开始 LLM 调用：{self._user_message[:30]}...")
            reply = self._llm_client.chat(self._user_message)
            self.finished.emit(reply)
        except Exception as e:
            logger.error(f"LLM 调用异常：{e}")
            self.error.emit(str(e))


class MessageBubble(QWidget):
    """
    单条消息气泡组件。

    根据消息角色（user/assistant）自动调整布局：
    - 用户消息：靠右，绿色背景
    - AI 消息：靠左，白色背景带阴影
    """

    def __init__(self, role: str, content: str, timestamp: str):
        """
        初始化消息气泡。

        Args:
            role: 消息角色（"user" 或 "assistant"）
            content: 消息文本内容
            timestamp: 格式化的时间戳（HH:MM）
        """
        super().__init__()
        self._role = role
        self._init_ui(content, timestamp)

    def _init_ui(self, content: str, timestamp: str) -> None:
        """构建消息气泡的 UI 布局。"""
        # 主布局（垂直）
        main_layout = QVBoxLayout()
        main_layout.setContentsMargins(12, 8, 12, 8)
        main_layout.setSpacing(2)

        is_user = self._role == "user"

        # 顶部标签（"我" 或 "桌宠"）
        sender_label = QLabel("我" if is_user else "桌宠")
        sender_label.setStyleSheet(
            "color: #999999; font-size: 10pt; background: transparent;"
        )
        if is_user:
            sender_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        else:
            sender_label.setAlignment(Qt.AlignmentFlag.AlignLeft)

        # 气泡内容
        bubble = QLabel(content)
        bubble.setWordWrap(True)
        bubble.setTextFormat(Qt.TextFormat.PlainText)
        bubble.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        # 设置最大宽度，防止气泡过宽
        bubble.setMaximumWidth(380)

        if is_user:
            # 用户气泡：微信绿背景，白色文字，靠右
            bubble.setStyleSheet("""
                QLabel {
                    background-color: #95EC69;
                    color: #000000;
                    border-radius: 12px;
                    padding: 10px 12px;
                    font-size: 12pt;
                }
            """)
            bubble.setAlignment(Qt.AlignmentFlag.AlignRight)
        else:
            # AI 气泡：白色背景，深色文字，带阴影效果
            bubble.setStyleSheet("""
                QLabel {
                    background-color: #FFFFFF;
                    color: #333333;
                    border-radius: 12px;
                    padding: 10px 12px;
                    font-size: 12pt;
                    border: 1px solid #E8E8E8;
                }
            """)
            bubble.setAlignment(Qt.AlignmentFlag.AlignLeft)

        # 时间戳标签
        time_label = QLabel(timestamp)
        time_label.setStyleSheet(
            "color: #CCCCCC; font-size: 9pt; background: transparent;"
        )
        if is_user:
            time_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        else:
            time_label.setAlignment(Qt.AlignmentFlag.AlignLeft)

        # 组装布局
        main_layout.addWidget(sender_label)
        main_layout.addWidget(bubble)
        main_layout.addWidget(time_label)

        # 消息整体对齐
        if is_user:
            main_layout.setAlignment(Qt.AlignmentFlag.AlignRight)
        else:
            main_layout.setAlignment(Qt.AlignmentFlag.AlignLeft)

        self.setLayout(main_layout)
        self.setStyleSheet("background: transparent;")


class ChatWindow(QWidget):
    """
    聊天窗口主界面。

    布局结构（垂直）：
    ┌──────────────────────────┐
    │  标题栏（50px）          │
    │  🤖 桌宠聊天  [清空][✕] │
    ├──────────────────────────┤
    │                          │
    │  消息展示区              │
    │  (QScrollArea)           │
    │                          │
    ├──────────────────────────┤
    │  输入区（60px）          │
    │  [输入框        ] [发送] │
    └──────────────────────────┘
    """

    # 自定义信号：请求在 UI 线程中插入一条 AI 回复
    _ai_reply_signal = Signal(str)

    def __init__(self, llm_client: BaseLLMClient, exapi_client: ExAPIClient):
        """
        初始化聊天窗口。

        Args:
            llm_client: LLM 客户端实例（依赖注入）
            exapi_client: ExAPI 客户端实例（依赖注入）
        """
        super().__init__()
        self._llm_client = llm_client
        self._exapi_client = exapi_client
        self._worker: LLMChatWorker | None = None
        self._is_sending: bool = False

        self._init_ui()

        # 连接内部信号
        self._ai_reply_signal.connect(self._on_ai_reply_received)

    def _init_ui(self) -> None:
        """初始化聊天窗口的完整界面。"""
        self.setWindowTitle("🤖 桌宠聊天")
        self.resize(500, 700)
        self._center_on_screen()

        # 全局样式
        self.setStyleSheet("""
            ChatWindow {
                background-color: #F0F0F0;
            }
        """)

        # 根布局
        root_layout = QVBoxLayout()
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # === 顶部标题栏 ===
        title_bar = self._create_title_bar()
        root_layout.addWidget(title_bar)

        # === 消息展示区 ===
        self._message_area = self._create_message_area()
        root_layout.addWidget(self._message_area, stretch=1)

        # === 底部输入区 ===
        input_area = self._create_input_area()
        root_layout.addWidget(input_area)

        self.setLayout(root_layout)

    def _center_on_screen(self) -> None:
        """将窗口移动到屏幕中央。"""
        screen = self.screen()
        if screen:
            screen_geometry = screen.availableGeometry()
            x = (screen_geometry.width() - self.width()) // 2
            y = (screen_geometry.height() - self.height()) // 2
            self.move(x, y)

    def _create_title_bar(self) -> QWidget:
        """
        创建顶部标题栏。

        布局：[🤖 桌宠聊天] ............ [清空对话] [关闭]

        Returns:
            标题栏 QWidget
        """
        bar = QWidget()
        bar.setFixedHeight(50)
        bar.setStyleSheet("""
            QWidget {
                background-color: #FFFFFF;
                border-bottom: 1px solid #E0E0E0;
            }
        """)

        layout = QHBoxLayout()
        layout.setContentsMargins(16, 0, 8, 0)
        layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        # 标题文字
        title_label = QLabel("🤖 桌宠聊天")
        title_font = QFont()
        title_font.setPointSize(16)
        title_font.setBold(True)
        title_label.setFont(title_font)
        title_label.setStyleSheet("color: #333333; border: none; background: transparent;")
        title_label.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        # 清空对话按钮
        self._clear_btn = QPushButton("🗑️")
        self._clear_btn.setFixedSize(32, 32)
        self._clear_btn.setToolTip("清空对话")
        self._clear_btn.setStyleSheet("""
            QPushButton {
                background-color: transparent;
                border: none;
                border-radius: 6px;
                font-size: 14pt;
            }
            QPushButton:hover {
                background-color: #F0F0F0;
            }
        """)
        self._clear_btn.clicked.connect(self._on_clear_clicked)

        # 关闭按钮
        close_btn = QPushButton("✕")
        close_btn.setFixedSize(32, 32)
        close_btn.setToolTip("关闭窗口")
        close_btn.setStyleSheet("""
            QPushButton {
                background-color: transparent;
                border: none;
                border-radius: 6px;
                font-size: 14pt;
                font-weight: bold;
                color: #999999;
            }
            QPushButton:hover {
                background-color: #FFEBEE;
                color: #FF4444;
            }
        """)
        close_btn.clicked.connect(self._on_close_clicked)

        # 弹簧撑开左右
        layout.addWidget(title_label)
        layout.addStretch()
        layout.addWidget(self._clear_btn)
        layout.addWidget(close_btn)

        bar.setLayout(layout)
        return bar

    def _create_message_area(self) -> QScrollArea:
        """
        创建消息展示区（可滚动的消息列表）。

        Returns:
            QScrollArea 实例
        """
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        scroll_area.setStyleSheet("""
            QScrollArea {
                border: none;
                background-color: #F0F0F0;
            }
            QScrollBar:vertical {
                width: 6px;
                background: transparent;
            }
            QScrollBar::handle:vertical {
                background: #CCCCCC;
                border-radius: 3px;
                min-height: 20px;
            }
            QScrollBar::add-line:vertical,
            QScrollBar::sub-line:vertical {
                height: 0px;
            }
        """)

        # 消息列表容器
        self._message_container = QWidget()
        self._message_container.setStyleSheet("background-color: #F0F0F0;")
        self._message_layout = QVBoxLayout()
        self._message_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._message_layout.setContentsMargins(8, 8, 8, 8)
        self._message_layout.setSpacing(4)
        # 底部弹簧，将消息推到顶部
        self._message_layout.addStretch()
        self._message_container.setLayout(self._message_layout)

        scroll_area.setWidget(self._message_container)

        # 保存引用用于滚动控制
        self._scroll_area = scroll_area

        return scroll_area

    def _create_input_area(self) -> QWidget:
        """
        创建底部输入区。

        布局：[输入框........................] [发送]

        Returns:
            输入区 QWidget
        """
        bar = QWidget()
        bar.setFixedHeight(60)
        bar.setStyleSheet("""
            QWidget {
                background-color: #FFFFFF;
                border-top: 1px solid #E0E0E0;
            }
        """)

        layout = QHBoxLayout()
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        # 输入框
        self._input_field = QLineEdit()
        self._input_field.setPlaceholderText("输入消息...")
        self._input_field.setStyleSheet("""
            QLineEdit {
                border: 1px solid #E0E0E0;
                border-radius: 8px;
                padding: 8px 12px;
                font-size: 12pt;
                background-color: #F8F8F8;
                color: #333333;
            }
            QLineEdit:focus {
                border-color: #07C160;
                background-color: #FFFFFF;
            }
        """)
        self._input_field.returnPressed.connect(self._on_send_clicked)

        # 发送按钮
        self._send_btn = QPushButton("发送")
        self._send_btn.setFixedSize(80, 40)
        self._send_btn.setStyleSheet("""
            QPushButton {
                background-color: #07C160;
                color: #FFFFFF;
                border: none;
                border-radius: 8px;
                font-size: 12pt;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #06AD56;
            }
            QPushButton:pressed {
                background-color: #059048;
            }
            QPushButton:disabled {
                background-color: #CCCCCC;
                color: #999999;
            }
        """)
        self._send_btn.clicked.connect(self._on_send_clicked)

        layout.addWidget(self._input_field, stretch=1)
        layout.addWidget(self._send_btn)

        bar.setLayout(layout)
        return bar

    # ======================== 交互逻辑 ========================

    def _on_send_clicked(self) -> None:
        """处理发送按钮点击 / Enter 键按下事件。"""
        if self._is_sending:
            return

        text = self._input_field.text().strip()
        if not text:
            return

        # 1. 插入用户消息到界面
        self._insert_message("user", text)

        # 2. 清空输入框，保留焦点
        self._input_field.clear()
        self._input_field.setFocus()

        # 3. 禁用发送按钮，防止重复提交
        self._set_sending_state(True)

        # 4. 在后台线程中调用 LLM
        self._worker = LLMChatWorker(self._llm_client, text)
        self._worker.finished.connect(self._on_ai_reply_received)
        self._worker.error.connect(self._on_llm_error)
        self._worker.start()
        logger.debug(f"LLM 后台线程已启动：{text[:30]}...")

    @Slot(str)
    def _on_ai_reply_received(self, reply: str) -> None:
        """
        收到 LLM 回复后的处理（在主线程中执行）。

        1. 插入 AI 消息到界面
        2. 恢复发送按钮状态
        3. 清理工作线程
        4. 通过 ExAPI 发送气泡到桌宠（异步）

        Args:
            reply: AI 回复文本
        """
        # 1. 插入 AI 消息
        self._insert_message("assistant", reply)

        # 2. 恢复 UI 状态
        self._set_sending_state(False)
        self._cleanup_worker()

        # 3. 发送气泡到桌宠（异步，不阻塞 UI）
        if reply:
            asyncio.ensure_future(self._send_bubble_async(reply))

    @Slot(str)
    def _on_llm_error(self, error_msg: str) -> None:
        """
        LLM 调用出错时的处理。

        Args:
            error_msg: 错误描述
        """
        self._insert_message("assistant", f"❌ 出错了：{error_msg}")
        self._set_sending_state(False)
        self._cleanup_worker()

    def _insert_message(self, role: str, content: str) -> None:
        """
        向消息列表插入一条消息气泡。

        必须在主线程中调用。

        Args:
            role: 消息角色（"user" 或 "assistant"）
            content: 消息文本内容
        """
        timestamp = datetime.now().strftime("%H:%M")
        bubble = MessageBubble(role, content, timestamp)

        # 移除底部的 stretch，插入消息，再添加 stretch
        if self._message_layout.count() > 0:
            stretch_item = self._message_layout.takeAt(
                self._message_layout.count() - 1
            )
        else:
            stretch_item = None

        self._message_layout.addWidget(bubble)

        if stretch_item is not None:
            self._message_layout.addItem(stretch_item)
        else:
            self._message_layout.addStretch()

        # 自动滚动到底部
        self._scroll_to_bottom()

    def _scroll_to_bottom(self) -> None:
        """将消息展示区滚动到最底部。"""
        # 使用 QTimer 延迟滚动，确保布局已更新
        from PySide6.QtCore import QTimer
        QTimer.singleShot(50, self._do_scroll)

    def _do_scroll(self) -> None:
        """执行实际的滚动操作。"""
        scrollbar = self._scroll_area.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def _set_sending_state(self, is_sending: bool) -> None:
        """
        设置发送状态，禁用/启用发送按钮和输入框。

        Args:
            is_sending: 是否正在发送中
        """
        self._is_sending = is_sending
        self._send_btn.setEnabled(not is_sending)
        self._input_field.setEnabled(not is_sending)
        if is_sending:
            self._send_btn.setText("...")
        else:
            self._send_btn.setText("发送")

    def _cleanup_worker(self) -> None:
        """清理后台工作线程。"""
        if self._worker is not None:
            self._worker.finished.disconnect()
            self._worker.error.disconnect()
            self._worker.quit()
            self._worker.wait()
            self._worker = None

    async def _send_bubble_async(self, text: str) -> None:
        """
        异步发送气泡到桌宠（通过 ExAPI）。

        发送失败不影响聊天功能，静默处理。

        Args:
            text: 要发送的文本
        """
        try:
            result = await self._exapi_client.send_bubble(text)
            if result:
                logger.debug("气泡发送成功")
            else:
                logger.debug("气泡发送失败（ExAPI 未连接或超时）")
        except Exception as e:
            logger.error(f"气泡发送异常：{e}")

    # ======================== 按钮事件 ========================

    def _on_clear_clicked(self) -> None:
        """清空对话按钮点击处理。"""
        self._llm_client.clear_history()

        # 清空消息列表（保留 stretch）
        while self._message_layout.count() > 1:
            item = self._message_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        logger.info("对话已清空")

    def _on_close_clicked(self) -> None:
        """关闭按钮点击处理：隐藏窗口，保留状态。"""
        self.hide()
        logger.debug("聊天窗口已隐藏")

    def closeEvent(self, event) -> None:
        """
        重写关闭事件：隐藏窗口而非销毁。

        保留所有对话历史和状态，再次打开时无需重新加载。
        """
        event.ignore()
        self.hide()
        logger.debug("聊天窗口已隐藏（通过窗口关闭按钮）")
