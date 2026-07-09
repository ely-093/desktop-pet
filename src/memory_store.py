"""
记忆库抽象层
定义 MemoryStore 抽象基类，为后续 RAG 长期记忆铺路。
初期提供 NoOpMemoryStore（空实现）和 FileMemoryStore（基于文件角色背景）。
"""

import logging
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


class MemoryStore(ABC):
    """
    记忆库抽象基类。

    后续接入 ChromaDB/FAISS 时，只需新增 VectorMemoryStore 实现类，
    并通过配置文件切换，其他代码零改动。
    """

    @abstractmethod
    def add(self, text: str) -> None:
        """添加一条记忆到记忆库。"""
        ...

    @abstractmethod
    def search(self, query: str, top_k: int = 5) -> list[str]:
        """
        检索与查询相关的记忆。

        Args:
            query: 查询文本
            top_k: 返回的最相关记忆数量

        Returns:
            相关记忆文本列表
        """
        ...

    @abstractmethod
    def get_system_context(self) -> str:
        """
        获取应注入到 system prompt 中的记忆上下文。

        Returns:
            格式化的记忆上下文字符串，无记忆时返回空字符串
        """
        ...


class NoOpMemoryStore(MemoryStore):
    """
    空实现记忆库。
    所有操作不做任何事，用于不需要记忆库的场景。
    """

    def add(self, text: str) -> None:
        pass

    def search(self, query: str, top_k: int = 5) -> list[str]:
        return []

    def get_system_context(self) -> str:
        return ""


class FileMemoryStore(MemoryStore):
    """
    基于文件的记忆库实现。

    在初始化时读取指定的文本文件作为角色背景设定，
    通过 get_system_context() 注入到 system prompt 中。

    不涉及向量检索，search() 目前返回空列表（后续可扩展关键词匹配）。
    """

    def __init__(self, file_path: str | Path):
        """
        初始化文件记忆库。

        Args:
            file_path: 角色背景设定文件的路径
        """
        self._file_path = Path(file_path)
        self._character_background: str = ""
        self._load_file()

    def _load_file(self) -> None:
        """加载角色背景文件。文件不存在时使用空字符串，不抛异常。"""
        try:
            if self._file_path.exists():
                content = self._file_path.read_text(encoding="utf-8").strip()
                if content:
                    self._character_background = content
                    logger.info(f"✅ 角色背景设定已加载：{self._file_path}")
                else:
                    logger.warning(f"⚠️ 角色背景文件为空：{self._file_path}")
            else:
                logger.warning(f"⚠️ 角色背景文件不存在：{self._file_path}")
        except Exception as e:
            logger.error(f"❌ 读取角色背景文件失败：{e}")

    def add(self, text: str) -> None:
        """当前不支持动态添加记忆，仅作为接口占位。"""
        logger.debug("FileMemoryStore.add() 暂不支持动态添加记忆")

    def search(self, query: str, top_k: int = 5) -> list[str]:
        """
        基于关键词匹配的简单检索（全量返回角色背景）。

        初期不做向量检索，如果角色背景非空则始终返回完整背景。
        """
        if self._character_background:
            return [self._character_background]
        return []

    def get_system_context(self) -> str:
        """
        获取应注入到 system prompt 的角色背景上下文。

        返回格式化的角色背景设定，用于拼接到 system prompt 中。
        """
        if not self._character_background:
            return ""

        return (
            "【角色背景设定】\n"
            f"{self._character_background}\n\n"
            "请严格依据以上角色背景设定进行角色扮演，保持角色设定的一致性。\n"
        )


def create_memory_store(memory_type: str, config) -> MemoryStore:
    """
    记忆库工厂函数。

    根据 memory_type 创建对应的 MemoryStore 实例。

    Args:
        memory_type: 记忆库类型（"noop" / "file" / "vector"）
        config: Config 实例

    Returns:
        MemoryStore 实例
    """
    if memory_type == "noop":
        logger.info("使用 NoOpMemoryStore（空记忆库）")
        return NoOpMemoryStore()

    if memory_type == "file":
        file_path = config.resolve_memories_path()
        logger.info(f"使用 FileMemoryStore，文件路径：{file_path}")
        return FileMemoryStore(file_path)

    if memory_type == "vector":
        # 预留：后续接入 ChromaDB/FAISS
        logger.warning("VectorMemoryStore 尚未实现，降级为 FileMemoryStore")
        file_path = config.resolve_memories_path()
        return FileMemoryStore(file_path)

    logger.warning(f"未知的记忆库类型 '{memory_type}'，使用 NoOpMemoryStore")
    return NoOpMemoryStore()
