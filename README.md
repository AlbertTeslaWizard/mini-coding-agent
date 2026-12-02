# Mini Coding Agent

## 1. 项目简介

Mini Coding Agent 是一个基于 Python 和大语言模型实现的轻量级命令行编程智能体。

本项目旨在从零实现 Coding Agent 的核心运行机制，在不依赖上层 Agent 框架的情况下，探索大语言模型如何通过工具调用、环境反馈和多轮迭代，自主完成代码理解、文件操作、任务规划及代码修复等任务。

项目目前使用 **OpenAI Python SDK**，通过 **Responses API** 兼容接口与大语言模型交互。

---

## 2. 核心机制

### 2.1 Agent Loop

Agent Loop 是整个 Coding Agent 的核心，通过不断进行模型决策、工具执行和状态更新，形成一个闭环决策系统。

其基本运行流程如下：

1. 将用户任务添加至历史上下文（History）。
2. 将当前历史上下文发送给大语言模型。
3. 保存模型返回的完整输出。
4. 从模型输出中提取所有 `function_call`。
5. 如果不存在工具调用，则结束循环并返回模型的最终回答。
6. 否则，依次执行对应工具，并通过 `call_id` 将工具调用结果与原始请求关联。
7. 将 `function_call_output` 添加至历史上下文，进入下一轮迭代。
8. 通过 `max_steps` 限制最大迭代次数，避免无限循环。

### 2.2 上下文管理

Agent 通过 History 维护交互过程中的上下文信息，主要包括：

| 信息类型 | 作用 |
| :--- | :--- |
| User Message | 保存用户任务 |
| Assistant Output | 保存模型输出 |
| Function Call | 保存模型发出的工具调用请求 |
| Function Call Output | 保存工具执行结果 |

每次模型调用结束后，需要将完整的 `response.output` 添加至 History，以保证上下文的完整性。

工具调用请求与执行结果通过 `call_id` 建立对应关系，保证工具调用协议的一致性。

### 2.3 闭环决策机制

从抽象角度来看，Agent Loop 主要由四个部分组成：

| 组成部分 | 对应实现 | 职责 |
| :--- | :--- | :--- |
| State | `history` | 维护交互状态 |
| Decision | `call_model()` | 进行模型决策 |
| Action | `execute_tool()` | 执行外部工具 |
| Observation | `function_call_output` | 获取环境反馈 |

大语言模型根据当前状态决定下一步行动，外部工具执行相应操作并返回结果，Agent 根据反馈更新状态，进而进行下一轮决策。

> 因此，Agent 不仅是对大语言模型的简单封装，更是一个由大语言模型驱动、能够与外部环境持续交互的**闭环决策系统**。

### 2.4 工具系统（Tool System）

工具系统是 Coding Agent 与外部环境进行交互的核心模块，使大语言模型能够突破纯文本生成的限制，具备文件操作、代码搜索、测试执行等能力。

本项目将工具系统划分为三个部分：

| 组成部分 | 对应实现 | 职责 |
| :--- | :--- | :--- |
| Tool Schema | `tools/schemas.py` | 定义工具名称、功能描述及参数规范 |
| Tool Dispatcher | `tools/dispatcher.py` | 解析工具调用请求，分派对应的本地函数 |
| Tool Implementation | `tools/*_ops.py` | 执行具体操作并返回结果 |

在模型调用过程中，通过 Responses API 的 `tools` 参数将工具定义提供给大语言模型。模型根据当前上下文决定是否调用工具，并生成包含工具名称和参数的 `function_call`。

一次完整的工具调用链路如下：

```text
Tool Schema ──tools──▶ LLM ──function_call──▶ Dispatcher
                                                  │
                                                  ▼
                                                  Tool Implementation
                                                  │
                                                  ▼
               History ◀── function_call_output ──┘
```

Tool Dispatcher 解析工具调用请求，执行对应的本地函数，并将执行结果返回至 Agent Loop。

这种设计实现了工具接口与具体实现的分离，使模型无需了解工具的底层实现细节。

> Schema 负责描述能力，LLM 负责决策，Dispatcher 负责调度，Tool Implementation 负责执行。

### 2.5 内置工具

目前项目实现了以下八种工具：

| 工具名称 | 类别 | 功能 |
| :--- | :---: | :--- |
| `read_file` | 读取 | 读取文件内容 |
| `list_dir` | 读取 | 查看目录结构 |
| `search_files` | 读取 | 搜索项目文件中的关键词 |
| `write_file` | 写入 | 创建新文件并写入内容 |
| `edit_file` | 写入 | 对已有文件进行精确的文本替换 |
| `delete_file` | 写入 | 删除已有文件 |
| `run_tests` | 执行 | 执行项目的 pytest 测试 |
| `run_shell` | 执行 | 执行受限制的 Shell 命令 |

工具通过统一的 Schema 进行描述，并由 Dispatcher 集中调度，从而实现模型决策与本地工具执行之间的解耦。

> 写入与执行类工具在落地前都需要人工确认，避免模型在未经许可的情况下修改文件或运行命令。

### 2.6 错误恢复机制

工具执行过程中可能出现参数错误、文件不存在、权限限制等异常情况。

对于可恢复的工具执行错误，Agent 将错误信息作为 `function_call_output` 添加至 History，而不是直接终止整个 Agent Loop。

大语言模型可以根据环境反馈重新分析当前状态、调整工具调用参数，或者选择其他工具继续完成任务：

- 读取文件失败时，可以先通过目录查询或文件搜索工具重新定位目标文件，随后再次尝试读取；
- 参数不合法时，可以根据错误信息修正参数后重新发起调用。

同时，系统通过 `max_steps` 限制最大迭代轮数，避免模型陷入无限循环。

这种机制使 Agent 具备基于环境反馈的基本错误恢复与自主纠错能力。

---

核心源码：[agent.py](./agent.py)、[tools/schemas.py](./tools/schemas.py)、[tools/dispatcher.py](./tools/dispatcher.py)
