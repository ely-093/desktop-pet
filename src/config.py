"""
配置管理模块
使用 python-dotenv 从 .env 文件加载配置，提供 Config 数据类统一管理所有配置项。
"""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

# 项目根目录（my-desktop-pet/）
PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Config:
    """应用配置数据类，所有字段均提供默认值，确保在 .env 缺失时仍可运行。"""

    # --- 模型配置 ---
    model_type: str = "deepseek"          # deepseek / openai / ollama
    model_name: str = "deepseek-chat"     # 具体模型名称
    deepseek_api_key: str = ""            # DeepSeek API 密钥
    openai_api_key: str = ""              # OpenAI API 密钥

    # --- ExAPI 配置 ---
    exapi_uri: str = "ws://127.0.0.1:10086"
    exapi_path: str = "/api"              # WebSocket 子路径，默认 /api
    lpk_model_path: str = ""              # 可选，模型文件路径

    # --- 对话配置 ---
    max_history: int = 10                 # 最大对话轮数（Token 估算失败时的降级方案）
    max_context_tokens: int = 32000       # 触发上下文压缩的 Token 阈值
    memories_file: str = "data/memories_all.txt"  # 角色背景设定文件路径

    # --- 记忆库配置（预留） ---
    memory_type: str = "file"             # file / noop / vector（预留）

    def resolve_lpk_path(self) -> str:
        """将相对路径的 lpk_model_path 解析为绝对路径。"""
        if not self.lpk_model_path:
            return ""
        path = Path(self.lpk_model_path)
        if not path.is_absolute():
            path = PROJECT_ROOT / path
        return str(path.resolve())

    def resolve_memories_path(self) -> Path:
        """将相对路径的 memories_file 解析为绝对路径。"""
        path = Path(self.memories_file)
        if not path.is_absolute():
            path = PROJECT_ROOT / path
        return path


def load_config(env_path: str | None = None) -> Config:
    """
    加载配置。

    加载顺序：
    1. 尝试从指定路径加载 .env 文件
    2. 如果未指定，从项目根目录加载 .env
    3. 如果 .env 不存在，使用所有字段的默认值（打印警告）

    Args:
        env_path: .env 文件的路径，为 None 时自动查找项目根目录

    Returns:
        Config 实例
    """
    if env_path is None:
        env_path = str(PROJECT_ROOT / ".env")

    if os.path.exists(env_path):
        load_dotenv(env_path)
    else:
        # .env 文件不存在时使用默认值，打印提示信息
        import logging
        logging.warning("⚠️ .env 文件未找到，使用默认配置。请复制 .env.example 为 .env 并填入密钥。")

    return Config(
        model_type=os.getenv("MODEL_TYPE", "deepseek"),
        model_name=os.getenv("MODEL_NAME", "deepseek-chat"),
        deepseek_api_key=os.getenv("DEEPSEEK_API_KEY", ""),
        openai_api_key=os.getenv("OPENAI_API_KEY", ""),
        exapi_uri=os.getenv("EXAPI_URI", "ws://127.0.0.1:10086"),
        exapi_path=os.getenv("EXAPI_PATH", "/api"),
        lpk_model_path=os.getenv("LPK_MODEL_PATH", ""),
        max_history=int(os.getenv("MAX_HISTORY", "10")),
        max_context_tokens=int(os.getenv("MAX_CONTEXT_TOKENS", "32000")),
        memories_file=os.getenv("MEMORIES_FILE", "data/memories_all.txt"),
        memory_type=os.getenv("MEMORY_TYPE", "file"),
    )
