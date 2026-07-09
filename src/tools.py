"""
工具调用抽象层（预留）
定义 Tool 抽象基类，后续接入 Agent 时只需实现具体工具类并注册。
"""

from abc import ABC, abstractmethod


class Tool(ABC):
    """
    工具抽象基类。

    每个 Tool 子类代表一个可供 LLM 调用的工具。
    LLM 通过 tool_call 机制选择并调用工具，工具返回执行结果。
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """工具名称，LLM 通过此名称识别和调用工具。"""
        ...

    @property
    @abstractmethod
    def description(self) -> str:
        """工具描述，用于 LLM 理解工具的用途和使用方式。"""
        ...

    @abstractmethod
    def execute(self, params: dict) -> str:
        """
        执行工具逻辑。

        Args:
            params: LLM 传入的参数字典

        Returns:
            工具执行结果的字符串表示
        """
        ...
