"""
ExAPI 连接器模块
通过 WebSocket 连接 Live2DViewerEX 的 ExAPI，发送文本气泡和控制指令。

ExAPI 协议说明：
- WebSocket 路径：/api
- 文本气泡：{"msg": 11000, "msgId": N, "data": {"id": 0, "text": "...", ...}}
- 加载模型：{"msg": 12000, "msgId": N, "data": {"id": 0, "file": "..."}}

设计原则：
- 连接失败不阻塞程序启动，仅打印警告
- 聊天功能完全独立于 ExAPI
- 所有操作带超时控制和指数退避重试
- 所有网络操作用 async/await 实现
"""

import asyncio
import json
import logging
from typing import Optional

import websockets
from websockets.asyncio.client import ClientConnection

logger = logging.getLogger(__name__)

# 重试参数
MAX_RETRIES = 3          # 最大重试次数
BASE_DELAY = 1.0          # 基础延迟（秒）
OPERATION_TIMEOUT = 3.0   # 单次操作超时（秒）

# ExAPI 默认 WebSocket 路径（已验证）
DEFAULT_PATH = "/api"

# ExAPI 消息类型常量
MSG_TEXT_BUBBLE = 11000   # 文本气泡
MSG_LOAD_MODEL = 12000    # 加载模型


class ExAPIClient:
    """
    Live2DViewerEX ExAPI WebSocket 客户端。

    负责与 Live2DViewerEX 建立 WebSocket 连接，
    发送文本气泡和模型控制指令。

    所有方法均为异步，通过 qasync 整合到 Qt 事件循环中。
    """

    def __init__(
        self,
        uri: str = "ws://127.0.0.1:10086",
        model_path: str = "",
        path: str = "",
    ):
        """
        初始化 ExAPI 客户端。

        Args:
            uri: ExAPI WebSocket 基础地址（不含路径）
            model_path: 自动加载的模型文件路径（可选）
            path: WebSocket 子路径，默认 "/api"
        """
        self.uri = uri.rstrip("/")
        self.model_path = model_path
        self._path = path or DEFAULT_PATH
        self.connected: bool = False
        self._ws: Optional[ClientConnection] = None
        self._msg_id: int = 0   # 消息 ID 自增计数器

    @property
    def full_uri(self) -> str:
        """返回完整的 WebSocket 连接地址。"""
        return f"{self.uri}{self._path}"

    def _next_msg_id(self) -> int:
        """获取下一个消息 ID（自增）。"""
        self._msg_id += 1
        return self._msg_id

    async def connect(self) -> bool:
        """
        建立 WebSocket 连接。

        连接失败时捕获异常，打印警告，不抛出异常。
        连接成功后自动加载 model_path 指定的模型。

        Returns:
            连接是否成功
        """
        target = self.full_uri
        logger.info(f"正在连接 ExAPI：{target}")
        try:
            self._ws = await asyncio.wait_for(
                websockets.connect(target),
                timeout=OPERATION_TIMEOUT,
            )
            self.connected = True
            logger.info(f"✅ ExAPI 连接成功")
            # 自动加载模型
            await self._load_model()
            return True
        except asyncio.TimeoutError:
            logger.warning(f"⚠️ ExAPI 连接超时：{target}")
        except websockets.InvalidStatus as e:
            logger.warning(f"⚠️ ExAPI 连接被拒绝：HTTP {e.response.status_code}")
        except Exception as e:
            logger.warning(f"⚠️ ExAPI 连接失败，桌宠气泡功能不可用：{e}")

        self.connected = False
        return False

    async def disconnect(self) -> None:
        """关闭 WebSocket 连接。"""
        if self._ws is not None:
            try:
                await self._ws.close()
            except Exception:
                pass
            self._ws = None
        self.connected = False
        logger.info("ExAPI 连接已关闭")

    async def _load_model(self) -> None:
        """
        加载 LPK 模型文件。

        如果 model_path 不为空，向 ExAPI 发送加载模型指令。
        指令发送失败时仅打印警告，不影响连接状态。

        ExAPI 指令格式：
        {"msg": 12000, "msgId": N, "data": {"id": 0, "file": "模型路径"}}
        """
        if not self.model_path:
            return

        try:
            instruction = {
                "msg": MSG_LOAD_MODEL,
                "msgId": self._next_msg_id(),
                "data": {
                    "id": 0,
                    "file": self.model_path,
                },
            }
            await self._send_raw(instruction)
            logger.info(f"✅ 模型加载指令已发送：{self.model_path}")
        except Exception as e:
            logger.warning(f"⚠️ 模型加载指令发送失败：{e}")

    async def send_bubble(self, text: str) -> bool:
        """
        向桌宠发送文本气泡。

        功能完全独立：即使 ExAPI 从未连接成功，聊天功能也正常工作。
        发送失败时进行指数退避重试，所有重试失败后静默返回 False。

        ExAPI 指令格式：
        {"msg": 11000, "msgId": N, "data": {"id": 0, "text": "...", "textFrameColor": 0, "textColor": 16777215, "duration": 30000}}

        Args:
            text: 要显示的文本内容

        Returns:
            发送是否成功
        """
        if not text or not text.strip():
            return False

        # 检测连接状态，必要时自动重连
        if not self.connected or self._ws is None:
            logger.debug("ExAPI 未连接，尝试自动重连...")
            connected = await self._retry_connect()
            if not connected:
                return False

        instruction = {
            "msg": MSG_TEXT_BUBBLE,
            "msgId": self._next_msg_id(),
            "data": {
                "id": 0,
                "text": text,
                "textFrameColor": 0x000000,
                "textColor": 0xFFFFFF,
                "duration": 30000,
            },
        }

        # 带指数退避重试的发送逻辑
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                await asyncio.wait_for(
                    self._send_raw(instruction),
                    timeout=OPERATION_TIMEOUT,
                )
                logger.debug(f"✅ 气泡发送成功：{text[:30]}...")
                return True
            except asyncio.TimeoutError:
                logger.warning(f"⚠️ 气泡发送超时（第 {attempt}/{MAX_RETRIES} 次）")
            except websockets.ConnectionClosed:
                logger.warning(f"⚠️ WebSocket 连接已断开（第 {attempt}/{MAX_RETRIES} 次）")
                self.connected = False
                if attempt < MAX_RETRIES:
                    await self._retry_connect()
            except Exception as e:
                logger.error(f"❌ 气泡发送失败（第 {attempt}/{MAX_RETRIES} 次）：{e}")

            # 指数退避：1s, 2s, 4s
            if attempt < MAX_RETRIES:
                delay = BASE_DELAY * (2 ** (attempt - 1))
                logger.debug(f"等待 {delay:.0f}s 后重试...")
                await asyncio.sleep(delay)

        logger.error(f"❌ 气泡发送最终失败，已重试 {MAX_RETRIES} 次")
        return False

    async def _send_raw(self, data: dict) -> None:
        """
        通过 WebSocket 发送原始 JSON 数据。

        Args:
            data: 要发送的字典数据

        Raises:
            websockets.ConnectionClosed: 连接已关闭
            Exception: 其他发送错误
        """
        if self._ws is None:
            raise websockets.ConnectionClosed(None, None)
        message = json.dumps(data, ensure_ascii=False)
        await self._ws.send(message)

    async def _retry_connect(self) -> bool:
        """
        尝试重新连接 ExAPI，使用指数退避策略。

        Returns:
            重连是否成功
        """
        for attempt in range(1, MAX_RETRIES + 1):
            delay = BASE_DELAY * (2 ** (attempt - 1))
            logger.info(f"ExAPI 重连尝试 {attempt}/{MAX_RETRIES}（等待 {delay:.0f}s）...")
            await asyncio.sleep(delay)
            if await self.connect():
                return True
        logger.error(f"❌ ExAPI 重连最终失败，已尝试 {MAX_RETRIES} 次")
        return False
