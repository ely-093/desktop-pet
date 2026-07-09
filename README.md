# Live2DViewerEX 桌宠 AI 聊天助手

为 Live2DViewerEX 桌宠提供 AI 聊天能力的独立桌面应用。

## 架构概览

```
┌─────────────────────────────┐     ┌──────────────────────┐
│   本应用（控制层）           │     │  Live2DViewerEX      │
│                             │     │  （渲染层）          │
│  ┌───────────┐ ┌─────────┐  │     │                      │
│  │ launcher  │ │ chat    │  │     │  模型显示            │
│  │  .py      │ │ window  │  │     │  动作播放            │
│  │ (启动器)  │ │ .py     │  │     │  文本气泡渲染        │
│  └───────────┘ │ (聊天)  │  │     │                      │
│                └────┬────┘  │     │                      │
│                     │       │     │                      │
│  ┌──────────────────┼───────┼─────┼──────────────────┐   │
│  │  业务层          │       │     │                  │   │
│  │  ┌───────────┐   │   WebSocket (ExAPI)            │   │
│  │  │ llm_client│←──┤   ┌──┼─────┼──→ 气泡发送      │   │
│  │  │ .py       │   │   │  │     │                  │   │
│  │  └───────────┘   │   │  │     │                  │   │
│  │  ┌───────────┐   │   │  │     │                  │   │
│  │  │ exapi     │───┼───┘  │     │                  │   │
│  │  │ _client.py│   │      │     │                  │   │
│  │  └───────────┘   │      │     │                  │   │
│  │  ┌───────────┐   │      │     │                  │   │
│  │  │ memory    │   │      │     │                  │   │
│  │  │ _store.py │   │      │     │                  │   │
│  │  └───────────┘   │      │     │                  │   │
│  └──────────────────┘      └─────┴──────────────────┘   │
└─────────────────────────────┘
```

### 分层设计

| 层级 | 文件 | 职责 |
|------|------|------|
| UI 层 | `launcher.py`, `chat_window.py` | 界面展示、用户交互 |
| 业务层 | `llm_client.py`, `exapi_client.py` | 大模型对话、ExAPI 通信 |
| 抽象层 | `memory_store.py`, `tools.py` | 记忆库、工具调用接口 |

**UI 层与业务层通过依赖注入和 Signal 解耦**：替换 UI 框架时无需改动业务层。

## 快速开始

### 1. 安装依赖

```bash
# 默认源（海外）
pip install -r requirements.txt

# 清华镜像源（国内推荐）
pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

# 阿里云镜像源
pip install -r requirements.txt -i https://mirrors.aliyun.com/pypi/simple
```

### 2. 配置环境变量

```bash
cp .env.example .env
# 编辑 .env 文件，填入 API Key
```

### 3. 启动 Live2DViewerEX（可选，用于桌宠气泡）

在 Live2DViewerEX 中开启 **"远程访问"** 服务（设置 → 远程访问 → 启动服务），
确保端口与 `.env` 中 `EXAPI_URI` 一致（默认 `10086`）。

### 4. （可选）准备角色背景

编辑 `data/memories_all.txt`，写入桌宠角色的背景设定。

### 5. 启动应用

```bash
python -m src.main
```

## 配置说明

| 环境变量 | 默认值 | 说明 |
|----------|--------|------|
| `MODEL_TYPE` | `deepseek` | 模型类型：deepseek / openai / ollama |
| `MODEL_NAME` | `deepseek-chat` | 具体模型名称 |
| `DEEPSEEK_API_KEY` | - | DeepSeek API 密钥 |
| `OPENAI_API_KEY` | - | OpenAI API 密钥 |
| `EXAPI_URI` | `ws://127.0.0.1:10086` | ExAPI WebSocket 地址（含端口） |
| `EXAPI_PATH` | `/api` | WebSocket 子路径 |
| `LPK_MODEL_PATH` | - | 自动加载的模型文件路径 |
| `MAX_HISTORY` | `10` | 最大对话轮数 |
| `MAX_CONTEXT_TOKENS` | `32000` | 触发上下文压缩的 Token 阈值 |

### ExAPI 连接说明

Live2DViewerEX 需开启"远程访问"功能。默认连接地址为 `ws://127.0.0.1:10086/api`。
如果端口不同，修改 `EXAPI_URI`；如果路径不同，修改 `EXAPI_PATH`。
ExAPI 未连接不影响聊天功能，仅气泡不会显示在桌宠身上。

## 功能特性

- ✅ 多模型后端切换（DeepSeek / OpenAI / Ollama）
- ✅ 对话历史管理 & 上下文自动压缩
- ✅ 角色背景设定注入（通过 `memories_all.txt`）
- ✅ 微信风格聊天气泡
- ✅ ExAPI 容错：连接失败不影响聊天
- ✅ 记忆库和工具调用预留接口
- ✅ qasync 异步整合，无跨线程 UI 问题

## 项目结构

```
my-desktop-pet/
├── src/
│   ├── __init__.py
│   ├── main.py              # 程序入口
│   ├── config.py            # 配置管理
│   ├── launcher.py          # 启动器界面
│   ├── chat_window.py       # 聊天窗口界面
│   ├── llm_client.py        # LLM 客户端
│   ├── exapi_client.py      # ExAPI 连接器
│   ├── memory_store.py      # 记忆库抽象
│   └── tools.py             # 工具调用抽象
├── data/
│   └── memories_all.txt     # 角色背景设定
├── requirements.txt
├── .env.example
└── README.md
```

## 扩展指南

### 新增模型后端

在 `llm_client.py` 中新增一个 `BaseLLMClient` 子类，并在 `create_llm_client()` 工厂函数中注册。

### 新增工具

在 `tools.py` 中定义继承 `Tool` 的具体工具类，将实例注册到 `llm_client.tools` 列表。

### 接入向量数据库

实现 `MemoryStore` 的 `VectorMemoryStore` 子类，在 `config.py` 中设置 `MEMORY_TYPE=vector`。
