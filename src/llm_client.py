"""
LLM 客户端模块
提供模型后端抽象、对话历史管理、上下文压缩和工具调用预留。

设计原则：
- 抽象基类模式 + 工厂模式，模型后端可无缝切换
- 对话历史自动管理，超 Token 阈值时触发滑动窗口 + 摘要压缩
- 记忆库和工具调用通过依赖注入，预留扩展点
"""

import logging
from abc import ABC, abstractmethod
from typing import Optional

from openai import OpenAI

from .memory_store import MemoryStore, NoOpMemoryStore
from .tools import Tool

logger = logging.getLogger(__name__)

# Token 估算尝试导入
try:
    import tiktoken

    _TOKENIZER_AVAILABLE = True
    # 使用 cl100k_base 编码器（GPT-4/DeepSeek 兼容）
    _TOKENIZER = tiktoken.get_encoding("cl100k_base")
except ImportError:
    _TOKENIZER_AVAILABLE = False
    _TOKENIZER = None
    logger.warning("tiktoken 未安装，将使用字符数估算 Token（不精确）")


def estimate_tokens(text: str) -> int:
    """
    估算文本的 Token 数。

    优先使用 tiktoken（精确），不可用时回退到字符数 / 2 的粗略估算。

    Args:
        text: 要估算的文本

    Returns:
        估算的 Token 数量
    """
    if _TOKENIZER_AVAILABLE and _TOKENIZER is not None:
        try:
            return len(_TOKENIZER.encode(text))
        except Exception:
            pass
    # 降级方案：中文约 1 字 ≈ 1.5 token，英文约 1 词 ≈ 1.3 token
    # 粗略按字符数 / 2 估算
    return len(text) // 2


class BaseLLMClient(ABC):
    """
    LLM 客户端抽象基类。

    定义统一的 chat() 接口，所有模型后端实现必须继承此类。
    新增模型时只需新增实现类并注册到工厂函数。
    """

    def __init__(
        self,
        api_key: str,
        base_url: str,
        model_name: str,
        system_prompt: str = "",
        max_history: int = 10,
        max_context_tokens: int = 32000,
        keep_recent_rounds: int = 5,
    ):
        """
        初始化 LLM 客户端。

        Args:
            api_key: API 密钥
            base_url: API 基础 URL
            model_name: 模型名称
            system_prompt: 系统提示词
            max_history: 最大对话轮数（Token 估算失败时的降级方案）
            max_context_tokens: 触发上下文压缩的 Token 阈值
            keep_recent_rounds: 压缩时保留的最近轮数
        """
        self.api_key = api_key
        self.base_url = base_url
        self.model_name = model_name
        self._system_prompt = system_prompt
        self.max_history = max_history
        self.max_context_tokens = max_context_tokens
        self.keep_recent_rounds = keep_recent_rounds

        # 对话历史：每项为 {"role": "user/assistant", "content": "..."}
        self.conversation_history: list[dict] = []

        # 历史对话摘要（上下文压缩后生成）
        self.summary: str = ""

        # 记忆库和工具（依赖注入）
        self.memory: MemoryStore = NoOpMemoryStore()
        self.tools: list[Tool] = []

    @abstractmethod
    def chat(self, user_message: str) -> str:
        """
        发送用户消息并获取 AI 回复。

        子类实现具体的 API 调用逻辑。

        Args:
            user_message: 用户消息文本

        Returns:
            AI 回复文本
        """
        ...

    def clear_history(self) -> None:
        """清空对话历史。"""
        self.conversation_history.clear()
        logger.info("对话历史已清空")

    def _build_system_prompt(self) -> str:
        """
        构建包含记忆上下文的完整 system prompt。

        拼接顺序：角色背景设定 → 对话摘要 → 基础 system prompt

        Returns:
            完整的 system prompt 字符串
        """
        parts = []

        # 1. 角色背景设定（来自记忆库）
        memory_context = self.memory.get_system_context()
        if memory_context:
            parts.append(memory_context)

        # 2. 对话摘要（上下文压缩后生成）
        if self.summary:
            parts.append(f"【历史对话摘要】\n{self.summary}")

        # 3. 基础 system prompt
        if self._system_prompt:
            parts.append(self._system_prompt)

        return "\n\n".join(parts) if parts else ""

    def _count_history_tokens(self) -> int:
        """
        计算当前对话历史的总 Token 数。

        包括 system prompt 和所有对话消息。

        Returns:
            总 Token 数
        """
        total = 0
        system_prompt = self._build_system_prompt()
        if system_prompt:
            total += estimate_tokens(system_prompt)

        for msg in self.conversation_history:
            total += estimate_tokens(msg.get("content", ""))

        return total

    def _compress_history(self) -> None:
        """
        压缩对话历史：保留最近 K 轮，将更早对话压缩为摘要。

        触发条件：总 Token 数超过 max_context_tokens。
        压缩策略：保留 keep_recent_rounds 轮完整对话，其余压缩为摘要。
        """
        if not self.conversation_history:
            return

        token_count = self._count_history_tokens()
        if token_count <= self.max_context_tokens:
            return

        logger.info(
            f"触发上下文压缩：当前 {token_count} tokens > 阈值 {self.max_context_tokens}"
        )

        # 保留最近 N 轮（每轮 = 1 user + 1 assistant）
        keep_count = self.keep_recent_rounds * 2
        if len(self.conversation_history) <= keep_count:
            # 历史太短但依然超限，保留所有
            logger.warning("历史对话太短但 Token 超限，跳过压缩")
            return

        old_history = self.conversation_history[:-keep_count]
        recent_history = self.conversation_history[-keep_count:]

        # 生成旧对话摘要
        try:
            summary_text = "\n".join(
                f"{'用户' if m['role'] == 'user' else 'AI'}：{m['content']}"
                for m in old_history
            )
            summary_prompt = (
                "请将以下对话历史压缩为一段不超过200字的摘要，"
                "保留关键信息和上下文：\n\n" + summary_text
            )

            client = OpenAI(api_key=self.api_key, base_url=self.base_url)
            response = client.chat.completions.create(
                model=self.model_name,
                messages=[{"role": "user", "content": summary_prompt}],
                max_tokens=300,
                temperature=0.3,
            )
            self.summary = response.choices[0].message.content or ""
            logger.info(f"✅ 上下文压缩完成，摘要：{self.summary[:50]}...")
        except Exception as e:
            logger.error(f"❌ 上下文压缩失败：{e}，回退到截断模式")
            # 降级：直接丢弃旧对话，不生成摘要
            self.summary = "（更早的对话因过长已被省略）"

        # 替换历史为最近 N 轮
        self.conversation_history = recent_history

    def _handle_tool_calls(self, tool_calls: list) -> list[dict]:
        """
        处理 LLM 返回的 tool_calls（预留）。

        初期仅打印日志，不实际执行任何工具。
        后续接入 Agent 时，在此处实现完整的 tool_call 执行循环。

        Args:
            tool_calls: LLM 返回的 tool_calls 列表

        Returns:
            工具执行结果列表（初期为空）
        """
        results = []
        for tc in tool_calls:
            func_name = tc.function.name if hasattr(tc, "function") else tc.get("function", {}).get("name", "unknown")
            logger.info(f"🔧 [预留] 检测到工具调用：{func_name}（暂不执行）")

            # 查找匹配的工具记录到结果中
            for tool in self.tools:
                if tool.name == func_name:
                    results.append({
                        "role": "tool",
                        "tool_call_id": tc.id if hasattr(tc, "id") else tc.get("id", ""),
                        "content": f"[工具 {func_name} 暂未启用]",
                    })
                    break
        return results


class DeepSeekClient(BaseLLMClient):
    """
    DeepSeek API 客户端。

    使用 OpenAI 兼容接口调用 DeepSeek 模型。
    """

    def __init__(
        self,
        api_key: str,
        model_name: str = "deepseek-chat",
        system_prompt: str = "",
        max_history: int = 10,
        max_context_tokens: int = 32000,
        keep_recent_rounds: int = 5,
    ):
        super().__init__(
            api_key=api_key,
            base_url="https://api.deepseek.com",
            model_name=model_name,
            system_prompt=system_prompt,
            max_history=max_history,
            max_context_tokens=max_context_tokens,
            keep_recent_rounds=keep_recent_rounds,
        )
        self._client = OpenAI(api_key=api_key, base_url="https://api.deepseek.com")

    def chat(self, user_message: str) -> str:
        """
        发送用户消息到 DeepSeek 并获取回复。

        流程：
        1. 检查 Token 数，必要时压缩上下文
        2. 构建 messages 列表
        3. 调用 API 获取回复
        4. 处理 tool_calls（预留）
        5. 更新对话历史

        Args:
            user_message: 用户消息文本

        Returns:
            AI 回复文本
        """
        # 1. 追加用户消息到历史
        self.conversation_history.append({"role": "user", "content": user_message})

        # 2. 检查并压缩上下文
        self._compress_history()

        # 3. 构建完整消息列表
        messages = []
        system_prompt = self._build_system_prompt()
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.extend(self.conversation_history)

        # 4. 调用 API
        try:
            logger.debug(f"发送 LLM 请求：{len(messages)} 条消息")
            response = self._client.chat.completions.create(
                model=self.model_name,
                messages=messages,
                temperature=0.8,
                max_tokens=1024,
            )
        except Exception as e:
            logger.error(f"❌ LLM API 调用失败：{e}")
            # 移除刚追加的用户消息，保持历史一致
            if self.conversation_history and self.conversation_history[-1]["role"] == "user":
                self.conversation_history.pop()
            return f"呜...主人，小咪好像卡住了喵~ (>_<) 错误：{e}"

        # 5. 处理返回结果
        choice = response.choices[0]
        message = choice.message

        # 6. 处理 tool_calls（预留）
        if message.tool_calls:
            tool_results = self._handle_tool_calls(message.tool_calls)

        # 7. 提取 AI 回复文本
        reply = message.content or ""
        logger.debug(f"LLM 回复：{reply[:50]}...")

        # 8. 追加 AI 回复到历史
        self.conversation_history.append({"role": "assistant", "content": reply})

        return reply


class OpenAIClient(BaseLLMClient):
    """
    OpenAI API 客户端。

    使用 OpenAI 官方 SDK 调用 GPT 系列模型。
    """

    def __init__(
        self,
        api_key: str,
        model_name: str = "gpt-4o-mini",
        system_prompt: str = "",
        max_history: int = 10,
        max_context_tokens: int = 32000,
        keep_recent_rounds: int = 5,
    ):
        super().__init__(
            api_key=api_key,
            base_url="https://api.openai.com/v1",
            model_name=model_name,
            system_prompt=system_prompt,
            max_history=max_history,
            max_context_tokens=max_context_tokens,
            keep_recent_rounds=keep_recent_rounds,
        )
        self._client = OpenAI(api_key=api_key)

    def chat(self, user_message: str) -> str:
        """发送用户消息到 OpenAI 并获取回复。逻辑同 DeepSeekClient。"""
        self.conversation_history.append({"role": "user", "content": user_message})
        self._compress_history()

        messages = []
        system_prompt = self._build_system_prompt()
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.extend(self.conversation_history)

        try:
            response = self._client.chat.completions.create(
                model=self.model_name,
                messages=messages,
                temperature=0.8,
                max_tokens=1024,
            )
        except Exception as e:
            logger.error(f"❌ LLM API 调用失败：{e}")
            if self.conversation_history and self.conversation_history[-1]["role"] == "user":
                self.conversation_history.pop()
            return f"抱歉，出了点问题... 错误：{e}"

        choice = response.choices[0]
        message = choice.message

        if message.tool_calls:
            self._handle_tool_calls(message.tool_calls)

        reply = message.content or ""
        self.conversation_history.append({"role": "assistant", "content": reply})
        return reply


class OllamaClient(BaseLLMClient):
    """
    Ollama 本地模型客户端。

    使用 OpenAI 兼容接口调用 Ollama 本地模型。
    """

    def __init__(
        self,
        model_name: str = "llama3",
        system_prompt: str = "",
        max_history: int = 10,
        max_context_tokens: int = 32000,
        keep_recent_rounds: int = 5,
        base_url: str = "http://localhost:11434/v1",
    ):
        super().__init__(
            api_key="ollama",  # Ollama 不需要真实 API Key
            base_url=base_url,
            model_name=model_name,
            system_prompt=system_prompt,
            max_history=max_history,
            max_context_tokens=max_context_tokens,
            keep_recent_rounds=keep_recent_rounds,
        )
        self._client = OpenAI(api_key="ollama", base_url=base_url)

    def chat(self, user_message: str) -> str:
        """发送用户消息到 Ollama 并获取回复。逻辑同 DeepSeekClient。"""
        self.conversation_history.append({"role": "user", "content": user_message})
        self._compress_history()

        messages = []
        system_prompt = self._build_system_prompt()
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.extend(self.conversation_history)

        try:
            response = self._client.chat.completions.create(
                model=self.model_name,
                messages=messages,
                temperature=0.8,
                max_tokens=1024,
            )
        except Exception as e:
            logger.error(f"❌ LLM API 调用失败：{e}")
            if self.conversation_history and self.conversation_history[-1]["role"] == "user":
                self.conversation_history.pop()
            return f"抱歉，出了点问题... 错误：{e}"

        choice = response.choices[0]
        message = choice.message

        if message.tool_calls:
            self._handle_tool_calls(message.tool_calls)

        reply = message.content or ""
        self.conversation_history.append({"role": "assistant", "content": reply})
        return reply


def create_llm_client(model_type: str, config) -> BaseLLMClient:
    """
    LLM 客户端工厂函数。

    根据 model_type 创建对应的客户端实例。
    新增模型后端时，只需在此函数中新增一个分支。

    Args:
        model_type: 模型类型（"deepseek" / "openai" / "ollama"）
        config: Config 实例

    Returns:
        BaseLLMClient 实例

    Raises:
        ValueError: 未知的模型类型
    """
    model_type = model_type.lower().strip()

    # 默认 system prompt
    default_prompt = (
        "你是一个可爱的桌宠AI助手，请用活泼亲切的语气与用户聊天。"
        "你的回答应该简短、有趣、有情感。"
    )

    if model_type == "deepseek":
        if not config.deepseek_api_key:
            logger.warning("⚠️ DeepSeek API Key 未设置，请检查 .env 文件")
        logger.info(f"创建 DeepSeekClient，模型：{config.model_name}")
        return DeepSeekClient(
            api_key=config.deepseek_api_key,
            model_name=config.model_name,
            system_prompt=default_prompt,
            max_history=config.max_history,
            max_context_tokens=config.max_context_tokens,
        )

    if model_type == "openai":
        if not config.openai_api_key:
            logger.warning("⚠️ OpenAI API Key 未设置，请检查 .env 文件")
        logger.info(f"创建 OpenAIClient，模型：{config.model_name}")
        return OpenAIClient(
            api_key=config.openai_api_key,
            model_name=config.model_name,
            system_prompt=default_prompt,
            max_history=config.max_history,
            max_context_tokens=config.max_context_tokens,
        )

    if model_type == "ollama":
        logger.info(f"创建 OllamaClient，模型：{config.model_name}")
        return OllamaClient(
            model_name=config.model_name,
            system_prompt=default_prompt,
            max_history=config.max_history,
            max_context_tokens=config.max_context_tokens,
        )

    raise ValueError(
        f"未知的模型类型：'{model_type}'。支持的类型：deepseek, openai, ollama"
    )
