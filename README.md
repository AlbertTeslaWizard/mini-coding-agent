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

### 2.7 安全机制（Security Mechanism）

由于 Coding Agent 具备文件操作、命令执行等与外部环境交互的能力，仅依赖大语言模型自身的行为约束无法保证系统安全。因此，本项目在**模型决策**与**工具执行**之间建立了多层安全边界：

| 安全边界 | 控制手段 | 防范风险 |
| :--- | :--- | :--- |
| 工具级权限 | `allowed_tools` 两阶段校验 | 越权调用工具 |
| 文件系统 | 目录边界、类型、符号链接检查 | 路径遍历、越界访问 |
| 命令执行 | 命令白名单 + `shell=False` | 任意命令执行 |
| 人工确认 | 敏感操作前 HITL 确认 | 未经许可的修改 |
| 一致性检查 | 写入前比对原始内容 | 覆盖并发修改 |
| 资源限制 | 迭代轮数、超时、大小与输出截断 | 无限循环、上下文膨胀 |

#### 工具级权限控制

不同工作流通过 `allowed_tools` 声明其可使用的工具集合，权限控制覆盖两个阶段：

| 阶段 | 对应实现 | 行为 |
| :--- | :--- | :--- |
| 模型调用阶段 | `call_model()` | 按 `allowed_tools` 过滤 Tool Schema，限定模型可见的工具范围 |
| 工具执行阶段 | `run_agent()` | 再次校验 `function_call`，拒绝未经授权的工具调用 |

各工作流的权限划分如下：

| 工作流 | `allowed_tools` | 权限范围 |
| :--- | :--- | :--- |
| 默认 Agent | `None`（全部工具） | 读取、写入与执行 |
| `/plan` | `PLAN_TOOLS` | 只读（`read_file`、`list_dir`、`search_files`） |
| `/repair` | `REPAIR_TOOLS` | 读取 + `edit_file`，且禁止修改 `tests/` |
| `/apply` | `APPLY_TOOLS` | 读取 + 写入，不包含命令执行 |

```text
allowed_tools ──▶ 过滤 Tool Schema ──▶ LLM
                                       │
                                 function_call
                                       ▼
                          再次校验工具权限 ──▶ Dispatcher
```

这种设计体现了**最小权限原则**（Principle of Least Privilege）与**纵深防御**（Defense in Depth）的思想，避免将系统安全完全依赖于模型自身的行为约束。

#### 文件系统访问控制

文件操作工具统一通过路径解析与边界检查，确保目标位于当前项目目录之内：

```python
root = Path.cwd().resolve()
target = (root / path).resolve()

if not target.is_relative_to(root):
    return "Error: Access outside project is denied"
```

在此基础之上，不同文件操作还设置了以下限制：

| 限制项 | 说明 |
| :--- | :--- |
| 项目目录边界 | 所有文件操作均需通过 `is_relative_to()` 检查 |
| 文件类型 | 读写删仅允许 `.py`、`.md`、`.txt` |
| 符号链接 | `search_files` 跳过符号链接；`delete_file` 拒绝删除符号链接 |
| 受保护目录 | `/repair` 通过 `blocked_edit_dirs=("tests",)` 禁止修改测试文件 |
| 数量与大小 | `read_file` 截断至 10000 字符；`list_dir` 最多 100 条；`search_files` 最多 20 条匹配 |

这些机制用于降低路径遍历、越界访问及意外文件修改等风险。

#### 命令执行控制

Shell 工具采用严格的命令白名单（Allowlist）机制，仅允许执行预先定义的命令及参数组合：

| 命令 | 参数 |
| :--- | :--- |
| `pwd` | 无 |
| `ls` | 无 / `-la` |
| `git status --short` | 固定参数 |

命令先经 `shlex.split()` 解析为参数列表，再以元组形式与白名单精确匹配，参数数量或顺序不符的调用一律拒绝。执行阶段使用 `subprocess.run()` 的 `shell=False` 模式，避免 Shell 解释管道、重定向等特殊语法，并设置 15 秒超时与输出截断。

#### 人工确认机制

文件创建、修改、删除以及命令执行等操作，均需用户确认后才会真正执行：

| 工具 | 确认内容 |
| :--- | :--- |
| `edit_file` | 打印 Unified Diff，展示即将发生的变更 |
| `write_file` | 展示新文件路径与内容预览 |
| `delete_file` | 展示待删除文件路径 |
| `run_shell` | 展示工作目录与完整命令 |
| `run_tests` | 提示将执行项目测试代码 |

对于文件修改操作，系统首先生成 Unified Diff：

```diff
--- a/calculator.py
+++ b/calculator.py
@@ -1,2 +1,2 @@
 def add(a, b):
-    return a - b
+    return a + b
```

只有用户输入 `y` 后，变更才会落地。这种机制体现了 **Human-in-the-Loop（HITL）** 的设计思想，使用户保留对敏感操作的最终控制权。

#### 文件一致性检查

在等待用户确认文件修改期间，文件可能被其他程序或用户修改。因此，系统在真正写入文件之前会重新读取文件内容，并与确认前保存的原始字节进行比较：

- 内容一致：应用修改；
- 内容已变化：拒绝执行本次修改，避免覆盖其他操作产生的更新。

删除操作同样会在确认后重新校验文件状态。这种设计借鉴了**乐观并发控制**（Optimistic Concurrency Control）的思想，但尚未具备完整的原子提交保证。

#### 资源与迭代限制

系统通过以下限制降低无限循环、长时间执行及上下文过度增长等风险：

| 限制项 | 取值 | 对应实现 |
| :--- | :--- | :--- |
| 最大迭代轮数 | 默认 10，工作流 8 | `run_agent(max_steps=...)` |
| Shell 命令超时 | 15 秒 | `tools/shell_ops.py` |
| pytest 超时 | 30 秒 | `tools/pytest_ops.py` |
| 单文件编辑大小 | 1 MB | `edit_file()` |
| 新文件内容大小 | 100 KB | `write_file()` |
| 工具输出长度 | 截断至 10000 字符 | Shell 与 pytest 输出 |

#### 安全边界与局限性

当前项目的安全机制主要基于**应用层权限控制**与**人工确认**，尚未实现操作系统级沙箱隔离。未来可以从以下方向进一步完善：

- 引入独立的权限管理模块与分层权限配置；
- 增加文件冲突检测与合并机制；
- 基于容器技术提供隔离的执行环境。

> LLM 负责决策，权限策略负责授权，用户保留敏感操作的最终控制权。

---

核心源码：[agent.py](./agent.py)、[tools/schemas.py](./tools/schemas.py)、[tools/dispatcher.py](./tools/dispatcher.py)

安全机制源码：[tools/file_ops.py](./tools/file_ops.py)、[tools/shell_ops.py](./tools/shell_ops.py)、[tools/pytest_ops.py](./tools/pytest_ops.py)、[workflows/repair.py](./workflows/repair.py)
