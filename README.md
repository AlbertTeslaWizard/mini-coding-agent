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

目前项目实现了以下九种工具：

| 工具名称 | 类别 | 功能 |
| :--- | :---: | :--- |
| `read_file` | 读取 | 读取文件内容 |
| `list_dir` | 读取 | 查看目录结构 |
| `search_files` | 读取 | 搜索项目文件中的关键词 |
| `search_knowledge` | 读取 | 混合检索项目文档（Agentic RAG） |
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

### 2.8 工作流机制（Workflow System）

虽然 Agent Loop 能够通过大语言模型自主进行任务分析、工具调用与多轮迭代，但对于具有明确执行流程的任务，完全依赖模型自主决策可能导致执行顺序不确定、验证环节缺失以及资源浪费等问题。

因此，本项目在通用 Agent Loop 的基础上引入了工作流机制（Workflow）：通过确定性的程序逻辑控制整体任务流程，将需要智能分析与决策的部分交给大语言模型。

#### Agent 与 Workflow

| 对比维度 | Agent | Workflow |
| :--- | :--- | :--- |
| 控制逻辑 | 由 LLM 动态决策 | 由程序预先定义 |
| 执行路径 | 动态、不确定 | 相对确定 |
| 灵活性 | 较高 | 相对较低 |
| 可预测性 | 相对较低 | 较高 |
| 适用场景 | 开放式编程任务 | 具有明确流程的任务 |

本项目采用 Agent 与 Workflow 相结合的设计方式。各工作流复用统一的 `run_agent()`，通过任务指令、工具权限、上下文及终止条件等参数控制 Agent 的行为。

```text
                         User Input
                              │
                           main.py
                              │
        ┌─────────────┬───────┴───────┬─────────────┐
        ▼             ▼               ▼             ▼
     Default        /plan          /repair       /apply
        │             │               │             │
        └─────────────┴───────┬───────┴─────────────┘
                              ▼
                         Agent Loop
                              │
                              ▼
                         Tool System
```

> Workflow 负责流程编排与状态控制，LLM 负责智能分析与决策，外部工具负责执行与结果验证。

#### 内置工作流

| 工作流 | 对应实现 | 核心职责 |
| :--- | :--- | :--- |
| Plan Workflow | `workflows/plan.py` | 只读分析项目并生成实施计划 |
| Repair Workflow | `workflows/repair.py` | 基于 pytest 反馈进行迭代式代码修复 |
| Apply Workflow | `workflows/apply.py` | 执行经过用户审阅的实施计划 |

三个工作流均复用 `run_agent()`，避免重复实现模型调用、工具调度和上下文管理逻辑，体现了关注点分离（Separation of Concerns）与代码复用的设计思想。

#### Plan Workflow（规划工作流）

用户通过 `/plan <task>` 启动规划工作流。

该工作流使用独立的 History，并通过 `PLAN_TOOLS` 将 Agent 的工具权限限制在只读操作范围内：

- `list_dir`
- `search_files`
- `read_file`

Agent 根据用户任务检查项目结构与相关源码，并生成包含以下内容的实施计划：

1. 当前代码的分析结果；
2. 需要修改的文件及原因；
3. 具体实施步骤及顺序；
4. 修改完成后的验证方式。

规划阶段不允许修改文件、执行 Shell 命令或运行测试。这一限制同时作用于 Tool Schema 过滤与工具执行前的权限校验，而非仅依赖 Prompt 约束。

通过将规划与执行分离，用户可以在实际代码修改发生之前审阅技术方案，减少因需求理解偏差或不合理设计造成的返工。

#### Repair Workflow（修复工作流）

用户通过 `/repair <task>` 启动测试驱动的代码修复流程。该工作流首先执行 pytest，根据测试返回码判断是否需要进入修复阶段。

| pytest 返回码 | 工作流行为 |
| :--- | :--- |
| `0` | 所有现有测试通过，提示用户先添加失败的回归测试 |
| `1` | 存在失败测试，进入修复流程 |
| 其他返回码或无法解析 | 停止工作流并报告测试异常 |

进入修复阶段后，Workflow 将当前测试输出与用户任务提供给 Agent。Agent 分析失败原因并修改相关源码，随后由 Workflow 重新执行 pytest，验证修改结果。

```text
                        Initial Test
                              │
                        Tests failed?
                    ┌─────────┴─────────┐
                   No                  Yes
                    │                   │
                  Stop                  │
                                        │
                                        ▼
                        ┌───────────────────────────────┐
                        │          Repair Loop          │◀────────┐
                        │   ┌───────────────────────┐   │         │
                        │   │      Agent Loop       │   │         │
                        │   │      max_steps=8      │   │         │
                        │   └───────────────────────┘   │         │
                        └───────────────┬───────────────┘         │
                                        ▼                         │
                                   Run pytest                     │
                                        │                         │
                                  Tests passed?                   │
                              ┌─────────┴─────────┐               │
                             Yes                  No               │
                              │                   │               │
                           Success          Budget left?          │
                                          ┌───────┴───────┐       │
                                         No              Yes      │
                                          │               │       │
                                          │               └───────┘
                                          │
                                       Failed
```

上述流程图展示正常修复路径，省略测试异常、用户拒绝执行测试及 Agent 步数耗尽等提前退出分支。

为防止 Agent 通过修改测试文件使测试通过，修复工作流通过 `REPAIR_TOOLS` 限制工具权限（仅保留读取类工具与 `edit_file`），并通过 `blocked_edit_dirs=("tests",)` 禁止修改 `tests/` 目录中的文件。

pytest 的执行时机由 Workflow 控制，而不是由 LLM 自主决定。修复成功与否以实际测试返回码为判断依据，而非模型对任务完成情况的主观描述。

#### 双层循环机制（Dual-loop Mechanism）

Repair Workflow 采用双层循环结构：

| 对比维度 | 外层 Repair Loop | 内层 Agent Loop |
| :--- | :--- | :--- |
| 对应实现 | `repair_workflow()` | `run_agent()` |
| 控制参数 | `max_attempts=3` | `max_steps=8` |
| 控制粒度 | 一次修复尝试 | 一轮模型决策 |
| 反馈来源 | pytest 测试结果 | 工具执行结果 |
| 核心职责 | 修复流程控制与结果验证 | 问题分析与工具调用 |

外层循环负责控制修复尝试次数，并根据测试反馈决定是否进入下一轮修复；内层循环负责具体的代码分析、工具调用与文件修改。

默认配置下，整个 Repair Workflow 的资源调用次数上界为：

| 资源 | 最大逻辑调用次数 |
| :--- | :--- |
| LLM 调用 | `3 × 8 = 24` |
| pytest 调用 | `1 + 3 = 4` |

其中，pytest 调用次数包括一次初始测试以及最多三次修复后验证；LLM 调用次数不包含 SDK 层的自动重试请求。若测试提前通过，实际调用次数会低于该上界。

如果测试通过，工作流提前结束；如果 Agent 耗尽最大迭代步数仍未正常结束，工作流直接停止。

相比将全部推理预算分配给单次 Agent Loop，双层循环能够在正常修复轮次之间提供阶段性的外部验证与反馈，使 Agent 有机会及时调整修复策略，减少在错误方向上持续消耗计算资源的风险。

这一设计形成了两个不同粒度的闭环反馈系统：

- 内层闭环：模型决策 → 工具执行 → 环境反馈；
- 外层闭环：代码修复 → 测试验证 → 策略调整。

#### 跨修复轮次的上下文管理

Repair Workflow 在外层循环开始前初始化 History，并在各次修复尝试之间共享该 History。以下为外层循环的核心结构（节选）：

```python
history = []

for attempt in range(1, max_attempts + 1):
    instruction = f"""
        ...
        User task: {task}
        Current pytest output: {test_result}
    """

    agent_answer = run_agent(
        client=client,
        task=instruction,
        history=history,                    # 跨轮次共享
        max_steps=8,
        allowed_tools=REPAIR_TOOLS,
        blocked_edit_dirs=("tests",),
    )

    test_result = run_tests()               # 由 Workflow 重新验证
```

共享 History 使 Agent 能够利用之前的修复记录、工具执行结果及测试反馈，降低重复分析与重复尝试相同修复方案的可能性。

但随着修复轮次增加，历史上下文也会不断增长，带来额外的 Token 消耗、推理开销以及错误信息累积等问题。未来可以通过上下文压缩（Context Compression）保留关键修复经验，同时降低上下文资源开销。

#### Apply Workflow（执行工作流）

用户在审阅 `/plan` 生成的计划之后，可以通过 `/apply` 启动执行工作流。

规划与执行阶段通过以下数据结构传递状态：

```python
@dataclass(frozen=True)
class PendingPlan:
    task: str
    text: str
```

| 字段 | 作用 |
| :--- | :--- |
| `task` | 保存原始用户任务 |
| `text` | 保存 Agent 生成的实施计划 |

`PendingPlan` 使用不可变数据类设计，降低计划在运行过程中被意外修改的风险。

```text
                          User Task
                              │
                              ▼
                  Plan Workflow (read-only)
                              │
                              ▼
                   PendingPlan(task, text)
                              │
                              ▼
                        Human Review
                              │
                              ▼
                  /apply (explicit command)
                              │
                              ▼
                Apply Workflow (read & write)
                              │
                              ▼
               Human Approval for File Changes
                              │
                              ▼
                      Execution Result
```

待执行计划由 `main.py` 中的 `pending_plan` 保存，生命周期限定在当前 CLI 会话内：

- 新的 `/plan` 请求会清除之前的待执行计划；
- 没有待执行计划时，系统拒绝执行 `/apply`；
- 执行 `/apply` 时，系统先消费并清除当前待执行计划，再调用执行工作流。

Plan Workflow 与 Apply Workflow 不共享完整的 History，而是通过 `PendingPlan` 传递原始任务与实施计划。执行阶段重新初始化 History，并要求 Agent 在修改文件之前重新读取相关源码。

Apply Workflow 允许文件读取、创建、修改与删除，但不允许执行 Shell 命令或运行测试。`APPLY_TOOLS` 中包含读取与写入类工具，但明确排除了 `run_shell` 与 `run_tests`。

对于敏感文件操作，系统仍然保留操作级人工确认机制。通过 `stop_on_file_change_rejection=True`，当用户拒绝某次文件变更时，Agent Loop 将停止执行，但之前已经批准并完成的文件变更会被保留。

因此，当前系统具备两个层次的人工控制机制：

| 控制层次 | 实现方式 | 控制目标 |
| :--- | :--- | :--- |
| 任务级 | `/plan` → `/apply` | 用户决定是否接受整体实施方案 |
| 操作级 | 文件变更人工确认 | 用户决定是否允许具体文件操作 |

这种设计将规划与执行解耦，使 Agent 的智能决策过程更加可控。

#### 工作流状态一致性与局限性

由于规划阶段与执行阶段之间存在时间间隔，相关文件可能被用户或其他程序修改，导致原有实施计划与当前项目状态不一致。

当前 Apply Workflow 通过 Prompt 要求 Agent：

- 在修改文件之前重新读取相关源码；
- 当计划不再适用于当前文件状态时，停止执行并说明原因；
- 将文件修改限制在用户审阅的计划范围内。

但是，这些约束主要依赖 LLM 的指令遵循能力，尚未实现基于文件快照的工作流级确定性一致性检查，也未实现计划中文件操作范围的结构化强制校验。

现有的文件操作级一致性检查与工作流级一致性检查具有不同的职责：

| 一致性层次 | 检查范围 | 当前实现 |
| :--- | :--- | :--- |
| 文件操作级 | 用户确认操作期间的文件状态变化 | 本地文件状态检查 |
| 工作流级 | Plan 与 Apply 阶段之间的环境状态变化 | 主要依赖 Prompt |

未来可以从以下方向进一步完善工作流机制：

- **环境快照（Snapshot）：** 记录规划阶段相关文件的内容指纹，在执行计划之前进行确定性比较；
- **结构化计划（Structured Plan）：** 将自然语言计划扩展为包含文件、操作类型及依赖关系的结构化数据；
- **上下文压缩（Context Compression）：** 降低多轮修复过程中不断增长的上下文开销；
- **资源预算管理（Resource Budget Management）：** 引入全局 Token、时间及工具调用预算；
- **自适应资源分配（Adaptive Resource Allocation）：** 根据实际修复进展动态分配 Agent 迭代预算；
- **检查点与回滚（Checkpoint & Rollback）：** 支持修复失败后的状态恢复与工作流级变更管理。

> 将确定性的流程控制与结果验证交给程序，将不确定性的分析与决策交给 LLM，并将敏感操作的最终控制权保留给用户。

### 2.9 变更管理与回滚机制（Change Management & Rollback Mechanism）

由于大语言模型的决策具有不确定性，即使文件修改经过用户确认，也无法保证修改结果完全符合用户预期。

因此，本项目引入了基于**文件快照与变更栈**的变更管理机制，通过记录文件操作前后的状态，实现对已执行文件变更的追踪与安全撤销。

#### 变更管理架构

| 组成部分 | 对应实现 | 职责 |
| :--- | :--- | :--- |
| Change State | `main.py` | 维护会话级变更记录 |
| Change Propagation | Workflow、Agent Loop、Dispatcher | 传递变更记录 |
| Change Recording | `tools/file_ops.py` | 执行文件操作并记录变更 |
| Change Representation | `tools/change_log.py` | 定义文件变更数据结构 |
| Undo Mechanism | `undo_last_change()` | 执行安全撤销 |

```text
main.py
   │
   │ apply_changes
   ▼
Apply Workflow
   │
   ▼
Agent Loop
   │
   ▼
Tool Dispatcher
   │
   ▼
File Operation
   │
   │ append(FileChange)
   ▼
Change Stack
   │
   │ /undo
   ▼
Restore File State
```

变更记录由 `main.py` 统一维护，并通过可选参数 `changes` 逐层传递至工作流、Agent Loop、工具分派器与文件操作函数，实现状态管理与文件操作的解耦。

当前仅记录 `/apply` 工作流中成功执行的文件变更；普通对话与 `/repair` 工作流不传入变更列表，因此不会产生撤销记录。

#### 撤销操作使用方法（Undo Usage）

在 CLI 中输入 `/undo` 即可撤销最近一次通过 `/apply` 成功执行的文件变更。每次调用撤销变更栈顶的一条记录，可重复执行以按逆序连续撤销。

`/undo` 不接受额外参数，只作用于当前会话中 `/apply` 产生的变更；程序退出后变更栈会丢失。若目标文件在 `/apply` 之后被外部修改，撤销会被拒绝，栈顶记录保持不变。

#### 文件变更的抽象表示（Change Representation）

本项目通过统一的数据结构描述文件状态转换：

```python
@dataclass(frozen=True)
class FileChange:
    path: Path
    before: bytes | None
    after: bytes | None
```

其中，`before` 和 `after` 分别表示操作前后的文件状态，`None` 表示文件不存在。

| 操作 | Before | After | 逆操作 |
| :--- | :--- | :--- | :--- |
| Create | `None` | `bytes` | 删除文件 |
| Edit | `bytes` | `bytes` | 恢复原始内容 |
| Delete | `bytes` | `None` | 重新创建文件 |

操作类型可以通过 `before` 和 `after` 的组合推导，无需额外保存 `operation` 字段，从而减少冗余状态。

`frozen=True` 限制变更记录创建后的字段修改，降低历史状态被意外篡改的风险。

> 文件操作的本质是状态转换，撤销操作则是对历史状态的恢复。

#### 文件快照机制（Snapshot Mechanism）

本项目采用完整内容快照保存文件操作前后的状态。

```python
before = target.read_bytes()

# Generate modified content

target.write_bytes(after)

if changes is not None:
    changes.append(FileChange(target, before, after))
```

使用 `bytes` 而非 `str` 保存文件快照，可以避免文本编解码及换行符转换造成的信息丢失，实现文件内容的字节级恢复。

这种设计体现了**备忘录模式（Memento Pattern）**的基本思想，即保存对象的历史状态，并在需要时恢复。

当前快照仅包含文件路径与内容，不包含权限、时间戳等文件系统元数据。完整快照具有实现简单、恢复直接的优点，但会产生额外的内存开销。

#### 栈式变更管理（Stack-based Change Management）

系统通过 Python `list` 维护会话级变更栈：

```python
apply_changes: list[FileChange] = []
```

文件操作成功后，通过 `append()` 保存变更记录；执行 `/undo` 时读取栈顶记录，并在撤销成功后通过 `pop()` 移除该记录。

```text
        Change Stack

    ┌─────────────────┐
    │ V3 → V4         │ ◀── TOP
    ├─────────────────┤
    │ V2 → V3         │
    ├─────────────────┤
    │ V1 → V2         │
    └─────────────────┘

Forward: V1 → V2 → V3 → V4
Undo:    V1 ← V2 ← V3 ← V4
```

该机制遵循 **LIFO（Last In, First Out）** 原则。

由于后续修改可能依赖前序修改产生的状态，直接恢复较早的快照可能覆盖后续变更。栈式撤销能够按照状态转换的逆序恢复文件。

若需要支持任意历史操作的选择性撤销，则需要进一步处理操作依赖、逆向差异计算与变更冲突。

#### 变更记录与状态一致性（State Consistency）

当前实现遵循先执行文件操作、后记录变更的原则：

```python
target.write_bytes(after)

if changes is not None:
    changes.append(FileChange(target, before, after))
```

然而，文件操作与变更记录更新是两个独立操作。

| 执行顺序 | 潜在问题 |
| :--- | :--- |
| 先记录，后写入 | 写入失败时可能产生无效变更记录 |
| 先写入，后记录 | 写入后、记录前发生异常可能导致变更未被记录 |

仅调整执行顺序无法彻底解决状态一致性问题，其根本原因在于两个操作之间缺乏**原子性（Atomicity）**。

此外，当前变更记录保存在内存中，尚不具备持久性与崩溃恢复能力。

未来可以通过原子文件替换、补偿机制以及预写日志（Write-Ahead Logging，WAL）与恢复协议进一步提高可靠性。

#### 安全撤销机制（Safe Undo Mechanism）

文件在 Agent 完成修改之后，可能被用户或其他进程再次修改。因此，撤销操作不能无条件恢复历史快照。

```text
V1 ── Agent Edit ──▶ V2 ── External Edit ──▶ V3

Expected State: V2
Current State:  V3

V3 != V2  →  Reject Undo
```

对于创建与修改操作的撤销，系统首先检查当前文件内容是否与 `after` 快照一致：

```python
if not target.is_file() or target.read_bytes() != change.after:
    return (
        f"Error: {relative_path} changed since /apply. "
        "Nothing undone."
    )

if change.before is None:
    target.unlink()
else:
    target.write_bytes(change.before)
```

删除操作的撤销则通过独占创建（`xb`）恢复文件。若原路径已被新文件占用，则拒绝覆盖：

```python
try:
    with target.open("xb") as file:
        file.write(change.before)
except FileExistsError:
    return f"Error: {relative_path} already exists. Nothing undone."
```

撤销之前，系统还会重新校验目标路径仍位于项目根目录内且不包含符号链接，避免撤销操作被用于访问项目之外的路径。

若检测到外部修改，则拒绝撤销，避免覆盖用户的数据。撤销失败时，栈顶记录保持不变，用户可以在确认文件状态之后重试。

这种设计借鉴了**乐观并发控制（Optimistic Concurrency Control，OCC）**的思想，即不提前锁定文件，而是在执行操作前验证状态一致性。

| 对比维度 | 乐观并发控制 | 悲观并发控制 |
| :--- | :--- | :--- |
| 核心思想 | 检测冲突 | 提前限制并发访问 |
| 实现机制 | 快照、版本号、条件提交 | 互斥锁、排他锁 |
| 冲突处理 | 拒绝、重试或合并 | 阻塞等待 |

然而，当前实现尚未保证状态检查与文件写入之间的原子性，仍然存在 **TOCTOU（Time-of-Check to Time-of-Use）** 竞态条件：

```text
Agent                         External Process
  │                                  │
  ├── Check File State               │
  │                                  ├── Modify File
  ├── Restore Snapshot               │
  │                                  │
```

未来可以通过文件级锁将状态检查与写入纳入同一个临界区（Critical Section），并结合原子文件替换提高操作可靠性。

需要注意，锁只能约束受到同一同步机制控制的执行者，原子文件替换也不能单独消除 TOCTOU 竞态条件。

因此，当前机制能够检测常见的外部文件修改，但尚不具备严格的并发隔离与原子撤销保证。

> 安全撤销不仅需要知道如何恢复历史状态，还需要判断当前环境是否允许安全地恢复该状态。

#### 工作流级原子性（Workflow-level Atomicity）

当前项目采用文件操作级变更管理，而非工作流级事务管理。当 `/apply` 执行过程中发生失败或用户拒绝后续修改时，已经成功执行的变更不会自动回滚。

| 策略 | 优点 | 缺点 |
| :--- | :--- | :--- |
| 部分提交 | 保留已完成的修改，灵活性较高 | 可能产生中间不一致状态 |
| 事务式回滚 | 有利于维持相互依赖的文件状态一致性 | 实现复杂，回滚本身也可能失败 |

对于相互独立的文件变更，可以保留部分执行成果；对于具有强依赖关系的变更，事务式回滚更有利于维护系统一致性。

未来可以通过工作流标识（`workflow_id`）或分组变更栈管理同一次 `/apply` 产生的变更，并按照 LIFO 顺序执行工作流级撤销。

需要注意，补偿式回滚（Compensating Rollback）可能因外部修改或 I/O 异常而失败，因此自动回滚并不等价于严格的原子性保证。

#### Git 与 Undo 的区别

本项目通过 Git 实现 `/diff`，通过独立的文件快照机制实现 `/undo`。

| 对比维度 | Git | Agent Undo |
| :--- | :--- | :--- |
| 管理对象 | 项目版本与工作区变更 | Agent 执行的文件变更 |
| 恢复依据 | Git 版本或暂存区 | 操作前的 `before` 快照 |
| 撤销粒度 | 取决于 Git 操作 | 单次文件操作 |
| Git 仓库依赖 | 是 | 否 |

假设文件经历以下状态转换：

`V1 (Git Commit) → V2 (User Edit) → V3 (Agent Edit)`

当暂存区仍为 V1 时，`git restore` 会将文件恢复至 V1，而 `/undo` 可以精确恢复至 V2，保留用户此前尚未提交的修改。

因此，Git 与 Agent Undo 是相互补充的版本管理机制，而非简单的功能重复。

#### 持久化与崩溃恢复（Persistence & Crash Recovery）

当前变更栈存储于进程内存中，Agent 退出后撤销记录随之丢失，无法实现跨会话撤销。

未来可以通过 SQLite 等持久化存储方案保存变更记录，并进一步引入以下机制：

- **预写日志（WAL）**：在执行文件变更前持久化操作意图与快照。
- **恢复协议（Recovery Protocol）**：通过操作状态与文件内容检查，处理程序异常退出造成的不一致状态。
- **存储管理**：通过增量快照、内容去重和历史清理降低存储开销。
- **数据保护**：限制快照访问权限，防止历史源码及敏感信息泄露。

持久化存储本身无法保证文件操作与变更记录更新的原子性，仍需配合相应的崩溃恢复协议。

> 可靠的变更管理不仅需要支持历史状态恢复，还需要保证执行、记录与撤销过程中的状态一致性。

---

### 2.10 测试与评估机制（Testing & Evaluation Mechanism）

由于 Coding Agent 同时包含确定性的程序逻辑与不确定性的 LLM 决策，因此需要从两个层面验证系统：

| 维度 | Testing | Evaluation |
| :--- | :--- | :--- |
| 核心目标 | 验证系统逻辑的正确性 | 衡量 Agent 的任务完成能力 |
| 验证方式 | 确定性断言 | 统计性实验 |
| 主要指标 | 测试通过率、代码覆盖率 | 任务成功率、Token 消耗、耗时 |

#### 测试隔离（Test Isolation）

本项目使用 pytest 提供的 `tmp_path` 和 `monkeypatch` 构建独立的测试环境，避免文件操作污染真实项目及其他测试用例。

```python
def test_run_shell_pwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("builtins.input", lambda _: "y")

    result = run_shell("pwd")

    assert "Exit code: 0" in result
    assert str(tmp_path) in result
```

其中，`tmp_path` 为每个测试提供独立的临时目录，`monkeypatch.chdir()` 将工作目录切换到该目录；`monkeypatch.setattr()` 用于替换 `input()` 等外部交互接口，使测试无需人工输入即可运行。

测试用例应具备三个基本特征：

- **独立性：** 不依赖其他测试的执行结果；
- **可重复性：** 相同测试条件下能够获得一致的结果；
- **顺序无关性：** 测试结果不依赖测试用例的执行顺序。

#### 依赖注入与模拟测试（Dependency Injection & Test Double）

本项目通过参数传递 LLM Client，而非在 Agent Loop 内部创建客户端：

```python
def run_agent(client, task, history, ...):
    ...
    response = call_model(client, history, ...)
```

测试时可以注入具有相同接口的模拟客户端：

```python
client = NS(
    responses=NS(create=fake_create)
)
```

```text
                  Agent Loop
                       │
                   LLM Client
                  /          \
           Real Client    Fake Client
                │              │
            LLM API       Fixed Response
```

这种设计体现了**依赖注入（Dependency Injection）**的思想，使 Agent 运行逻辑与具体的 LLM 客户端解耦。

通过预设模型响应，可以在不调用真实 LLM 的情况下验证工具调度、权限控制、状态更新及循环终止等机制，降低测试成本并提高测试的确定性。

当前测试通过 `types.SimpleNamespace` 构造模拟响应，其 `responses.create` 接口与真实客户端保持一致，因此无需引入额外的 Mock 框架。

#### 测试体系（Testing Strategy）

测试不仅需要验证最终状态，还需要验证关键运行行为：

| 验证方式 | 验证对象 |
| :--- | :--- |
| State Verification | 文件内容、变更记录、返回结果 |
| Behavior Verification | 模型调用次数、用户确认次数、工具执行行为 |

本项目通过 `assert` 进行状态与行为验证。例如在 `/apply` 工作流测试中，同时检查文件状态与交互行为：

```python
assert "Edit rejected by user" in result
assert len(prompts) == len(answers)
assert len(model_calls) == 1
assert [path.read_text(encoding="utf-8") for path in paths] == [
    f"value = {value}\n" for value in expected_values
]
```

该断言组合验证了三点：拒绝修改后工作流立即停止、用户确认次数与预期一致、模型不再发起后续调用，且被拒绝的文件保持原始内容。

同时，本项目通过 `@pytest.mark.parametrize` 覆盖不同输入场景，减少重复测试代码：

```python
@pytest.mark.parametrize(
    ("answers", "expected_values"),
    [
        (["n"], [1, 1, 1]),
        (["y", "n"], [2, 1, 1]),
    ],
)
def test_apply_stops_after_rejected_edit(
    tmp_path, monkeypatch, answers, expected_values
):
    ...
```

当前 `tests/` 目录包含 6 个测试文件、20 个测试用例，覆盖计算器基础逻辑、文件搜索、Shell 白名单与命令注入防护、`/apply` 的确认、拒绝与撤销，以及 `/repair` 的测试目录保护等机制。

完整的 Coding Agent 测试体系可以采用经典的**测试金字塔（Test Pyramid）**：

```text
              /\
             /  \
            / E2E\
           /------\
          / Inte-  \
         / gration  \
        /------------\
       / Unit Testing \
      /________________\
```

| 测试层次 | 核心职责 |
| :--- | :--- |
| Unit Testing | 验证单个函数与模块 |
| Integration Testing | 验证 Agent、Workflow 与 Tool System 的协作 |
| End-to-End Testing | 验证真实 LLM 与完整系统的运行能力 |

测试数量通常遵循单元测试多于集成测试、集成测试多于端到端测试的原则。

模拟测试能够验证程序机制，但无法完全替代真实 LLM 环境下的端到端测试。

#### Agent 评估（Agent Evaluation）

对于具有不确定性的 Coding Agent，需要通过统一的 Benchmark 进行实验评估。

| 评估指标 | 含义 |
| :--- | :--- |
| Success Rate | 任务完成成功率 |
| Token Consumption | Token 消耗 |
| Latency | 任务执行耗时 |
| Tool Calls | 工具调用次数 |

Agent 的性能评价不应仅关注任务成功率，还需要综合考虑资源消耗与执行效率，在效果与成本之间取得平衡。

为了保证实验结果的可信度，应遵循以下原则：

- **控制变量（Controlled Experiment）：** 固定基础 LLM、测试任务、运行环境及资源预算，公平比较不同 Agent 架构。
- **消融实验（Ablation Study）：** 分别移除规划、错误恢复、双层循环等机制，分析各模块的独立贡献。
- **重复实验（Repeated Trials）：** 对任务进行多次独立运行，报告均值与标准差，降低随机性对实验结论的影响。

本项目已在 [docs/evaluation.md](./docs/evaluation.md) 中记录一组端到端评测：在独立 Git worktree 中启动 CLI，按预定义场景手动执行 `/plan`、`/apply`、`/repair` 与 `/undo`，并独立验证文件内容、Git 状态与回归测试结果，覆盖读取与解释、只读规划、拒绝或批准补丁、确认新建与删除、连续撤销、测试确认、修复闭环、部分批准、撤销冲突及 Shell 权限隔离等场景。

阶段结论：E01–E15 共 15 个预定场景全部通过，配套回归测试为 20 个用例。该评测当前以人工判定与确定性断言相结合的方式运行，尚未形成自动化 Benchmark。

> 评估的价值不仅在于证明 Agent 能够完成任务，更在于通过可重复的实验发现机制之间的差异。

当前项目主要通过 pytest 验证程序机制，未来可进一步构建标准化 Benchmark，实现对 Agent 任务完成能力与资源效率的系统性评估：

- 将评测场景脚本化，自动收集成功率、Token 消耗、耗时与工具调用次数；
- 固定模型、任务与环境配置，支持不同 Agent 架构的横向对比；
- 通过消融实验与重复实验量化各机制的独立贡献。

> Testing 保证系统机制的正确性，Evaluation 衡量系统的实际能力。可靠的 AI Engineering 需要将确定性的软件测试与统计性的实验评估相结合。

### 2.11 上下文工程（Context Engineering）

2.2 节介绍了 History 的基本组织方式；本节进一步讨论在有限的上下文窗口与计算资源下，如何为 LLM 提供准确、相关且及时的决策信息。

#### 上下文增长（Context Growth）

当前 Agent Loop 在每次模型调用时传入完整 History。假设初始上下文长度为 $C_0$，每轮新增 $\Delta C$ 个 Token，则第 $n$ 轮的输入长度为：

$$
C_n = C_0 + (n-1)\Delta C
$$

前 $n$ 轮的累计输入 Token 数量为：

$$
T_n = nC_0 + \frac{n(n-1)}{2}\Delta C
$$

| 指标 | 表达式 | 增长阶 |
| :--- | :--- | :--- |
| 单轮上下文长度 | $C_n = C_0 + (n-1)\Delta C$ | $O(n)$ |
| 累计输入 Token | $T_n = nC_0 + \dfrac{n(n-1)}{2}\Delta C$ | $O(n^2)$ |

因此，单轮上下文长度呈 $O(n)$ 增长，累计输入 Token 数量呈 $O(n^2)$ 增长。

即使 LLM 支持较大的上下文窗口，仍需通过上下文管理降低资源开销，减少无关信息对模型决策的干扰。

#### 上下文隔离（Context Isolation）

本项目采用共享与隔离相结合的上下文管理策略：

| 工作流 | History 管理策略 |
| :--- | :--- |
| Default Agent | 会话内共享 |
| Plan Workflow | 独立上下文 |
| Apply Workflow | 独立上下文 |
| Repair Workflow | 工作流内多轮修复共享 |

`/plan` 与 `/apply` 通过 `PendingPlan` 显式传递原始任务和规划结果，而非共享完整 History：

```python
# /plan：保存原始任务与规划结果
pending_plan = PendingPlan(task=command_task, text=text)

# /apply：仅传递 PendingPlan，工作流内部使用全新的 History
answer = apply_workflow(client=client, plan=pending_plan, changes=apply_changes)
```

`/repair` 内部共享 History，使 Agent 能够利用此前的修复经验与失败反馈：

```python
# /repair：同一工作流内的多次修复共享 History
history = []

for attempt in range(1, max_attempts + 1):
    agent_answer = run_agent(..., history=history, ...)
```

> 上下文隔离降低任务间的信息干扰，上下文共享则有利于连续任务中的知识复用。

#### 上下文压缩（Context Compaction）

常见的上下文压缩策略包括：

| 策略 | 核心思想 | 局限性 |
| :--- | :--- | :--- |
| Sliding Window | 保留近期历史 | 可能丢失早期关键信息 |
| Summarization | 将历史压缩为摘要 | 可能产生信息丢失或失真 |
| Selective Retention | 按任务相关性筛选信息 | 需要判断信息的重要程度 |

未来可采用混合压缩策略：

- 完整保留原始任务与关键约束；
- 尽可能保留近期操作及环境反馈；
- 对早期和中期历史进行摘要与选择性压缩；
- 保证工具调用与执行结果之间的协议完整性。

#### 上下文状态一致性（Context Consistency）

History 记录的是历史观察结果，并不一定代表外部环境的当前状态。当同一文件经过多次读取与修改时，旧版本内容可能干扰 LLM 的决策。

未来可以通过 `FileStateCache` 管理最近一次观察到的文件状态，并结合内容哈希等机制检测外部变更。在执行敏感操作前重新验证文件状态，发现冲突时暂停操作并重新读取。

压缩或删除历史记录时，还需要维护 `function_call` 与 `function_call_output` 的对应关系，避免破坏工具调用协议。

| 状态来源 | 特点 | 使用建议 |
| :--- | :--- | :--- |
| History 中的文件内容 | 历史观察，可能已经过期 | 修改前重新读取 |
| 当前文件系统 | 外部环境的真实状态 | 敏感操作前验证 |
| FileStateCache（未来） | 最近一次观察 + 内容哈希 | 检测变更与冲突 |

> 当历史上下文与实际环境发生冲突时，应以经过验证的当前环境状态为准。

#### 记忆管理（Memory Management）

| 概念 | 核心职责 |
| :--- | :--- |
| History | 记录交互与工具调用历史 |
| Short-term Memory | 维护当前任务的工作状态 |
| Long-term Memory | 持久化项目知识、用户偏好与历史经验 |
| Context Window | 承载当前模型调用的实际输入 |

长期记忆无需保存所有历史交互，而应选择具有长期价值的信息进行持久化，并在需要时检索、验证及注入上下文。

当前项目尚未实现自动上下文压缩、文件状态缓存及跨会话长期记忆，这些机制可作为未来的扩展方向。

> 上下文工程的核心并非向 LLM 提供尽可能多的信息，而是在有限的资源预算下，为其提供最有价值的信息。

### 2.12 整体软件架构（Software Architecture）

本项目采用模块化单体架构（Modular Monolith），通过模块划分、职责分离与接口协作，提高系统的可维护性、可扩展性及可测试性。

#### 模块化设计与关注点分离（Modularity & Separation of Concerns）

从逻辑职责上，系统可以划分为以下层次：

```text
              Presentation Layer
                  main.py
                     │
               Workflow Layer
                 workflows/
                     │
                 Agent Core
                  agent.py
                     │
                 Tool Layer
                   tools/
                     │
                Environment
        File System / Shell / pytest / Git
```

| 层次 | 对应模块 | 核心职责 |
| :--- | :--- | :--- |
| 交互层 | `main.py` | 用户交互、命令解析与会话状态管理 |
| 工作流层 | `workflows/` | 流程编排、任务控制与结果验证 |
| Agent 核心层 | `agent.py` | 模型决策、循环控制与上下文管理 |
| 工具层 | `tools/` | 工具定义、调度与具体执行 |
| 外部环境 | File System / Shell / Git / pytest | 提供执行环境与客观反馈 |

上述结构为逻辑分层，而非严格的单向依赖架构。当前交互层与工作流层也可以直接调用部分工具。

模块化设计有利于降低代码修改范围、支持多人协作、减少开发冲突，并提高模块的独立测试能力。但过度拆分也会增加接口数量、通信成本与维护复杂度。

> 模块化设计的目标不是增加模块数量，而是建立合理的职责边界。

#### 高内聚与低耦合（High Cohesion & Low Coupling）

- **高内聚（High Cohesion）：** 将紧密相关的功能组织在同一模块中。
- **低耦合（Low Coupling）：** 通过稳定的接口减少模块之间的实现依赖。

本项目将文件操作、Shell 执行、测试执行及工具调度分别封装，使 Agent Core 无需了解各工具的内部实现。

在接口及行为契约保持稳定的情况下，工具内部实现的修改通常不需要影响 Agent Loop。

低耦合并不意味着消除所有依赖，而是减少不必要的依赖。

#### 交互与核心逻辑解耦（Presentation Decoupling）

当前项目仍在 Agent Core 和工具实现中直接使用 `print()` 与 `input()`，因此核心逻辑尚未完全独立于 CLI。

未来可以通过统一的交互接口、回调函数或事件机制，将日志输出、执行进度及人工确认与核心逻辑解耦。

```text
      CLI       Web       IDE
       │         │         │
       └─────────┼─────────┘
                 │
        Interaction Interface
                 │
             Agent Core
                 │
             Tool System
```

通过交互层与核心逻辑分离，同一套 Agent Core 可以服务于不同的客户端，而无需重复实现核心机制。

#### 依赖注入与依赖倒置（DI & DIP）

当前项目通过参数传递 LLM Client：

```python
def run_agent(client, task, history, ...):
    response = call_model(client, history, ...)
```

这种方式体现了依赖注入（Dependency Injection），使客户端的创建与使用相互分离，并支持模拟测试。

但 `call_model()` 仍依赖 `client.responses.create()`，尚未完全消除对具体 API 协议的依赖。

| 概念 | 核心思想 |
| :--- | :--- |
| Dependency Injection（DI） | 从外部提供依赖，而非在模块内部创建 |
| Dependency Inversion（DIP） | 高层与低层模块依赖稳定的抽象接口 |
| Adapter Pattern | 将不同外部接口转换为统一的内部接口 |

未来可以引入统一的 `LLMProvider` 接口，由不同供应商的 Adapter 处理消息格式、工具调用及响应转换。

```text
              Agent Core
                   │
              LLMProvider
                   ▲
       ┌───────────┼───────────┐
       │           │           │
    OpenAI       Claude      Gemini
    Adapter      Adapter     Adapter
```

在统一接口能够表达所需能力的前提下，新增模型供应商无需修改 Agent Loop。

当前项目规模较小，暂不引入完整的 Provider 抽象层，而是根据实际扩展需求逐步演进。

#### 状态管理与有限状态机（State Management & FSM）

当前项目通过以下变量维护会话与工作流状态：

| 状态变量 | 核心职责 |
| :--- | :--- |
| `history` | 维护会话上下文 |
| `pending_plan` | 保存待执行的实施计划 |
| `apply_changes` | 保存已执行的文件变更 |

其中，通过判断 `pending_plan is None` 限制 `/apply` 的执行，体现了隐式状态管理的思想。

未来可以通过有限状态机（Finite State Machine，FSM）显式定义工作流状态及合法的状态转换。

```text
               IDLE
                 │ /plan
                 ▼
              PLANNING
                 │ 规划成功
                 ▼
              PLAN_READY
                 │ /apply
                 ▼
              APPLYING
                 │
       ┌─────────┼─────────┐
       ▼         ▼         ▼
   COMPLETED   FAILED   CANCELLED
```

对于部分文件已经修改、后续操作被取消的情况，可以分别记录工作流终止原因与实际执行进度，避免将取消、失败和部分完成混为一谈。

显式状态机具有以下优势：

- 明确合法的状态转换，避免非法操作；
- 集中管理复杂的工作流状态；
- 提高状态转换的可测试性与可追踪性；
- 为暂停、恢复、Checkpoint 和异步执行提供基础。

当前项目尚未实现显式有限状态机，可在工作流复杂度进一步提高时引入。

> 良好的软件架构并非追求最复杂的抽象，而是在当前复杂度与未来扩展需求之间取得平衡。

### 2.13 系统可靠性与可观测性（Reliability & Observability）

可靠的 Coding Agent 不仅需要具备任务执行能力，还需要能够识别异常、控制资源消耗、定位运行问题，并在发生故障时安全恢复。

#### 结构化错误处理（Structured Error Handling）

当前工具系统主要通过字符串返回执行结果及错误信息：

```python
return f"Error: Tool execution failed: {e}"
```

这种方式实现简单，便于 LLM 理解，但不利于程序确定性地识别错误类型及执行恢复策略。

当前项目已对少量关键错误做了确定性识别：文件修改被用户拒绝时，`tools/file_ops.py` 返回固定错误字符串，`agent.py` 通过 `FILE_CHANGE_REJECTIONS` 精确匹配该结果，从而在 `/apply` 中立即终止工作流，而不是继续把错误交给模型反复尝试。

```python
FILE_CHANGE_REJECTIONS = {
    ("edit_file", EDIT_REJECTED),
    ("write_file", CREATE_REJECTED),
    ("delete_file", DELETE_REJECTED),
}
```

但这一机制依赖字符串精确匹配，属于特例处理。未来可以引入统一的结构化结果：

```python
@dataclass
class ToolResult:
    success: bool
    output: str
    error_code: str | None = None
    retryable: bool = False
```

不同类型的错误应采用不同的处理策略：

| 错误类型 | 处理策略 |
| :--- | :--- |
| 文件不存在 | 返回 Agent，重新定位文件 |
| 参数不合法 | 返回 Agent，修正参数 |
| 网络超时 | 有限次数重试 |
| API Key 无效 | 停止任务并通知用户 |
| 权限不足 | 拒绝操作或请求合法授权 |

> LLM 负责分析与决策，确定性程序负责异常分类、策略执行与安全兜底。

#### 重试与幂等性（Retry & Idempotency）

当前项目通过 SDK 的 `max_retries=5` 和 `timeout=60.0` 提供基础的 API 请求重试与超时控制。

然而，并非所有失败操作都适合自动重试。幂等性描述了同一操作重复执行时，对目标状态产生的最终效果是否一致。

| 操作 | 通常具有幂等性 |
| :--- | :---: |
| 读取文件 | 是 |
| 删除指定文件 | 是 |
| 使用相同内容覆盖文件 | 是 |
| 追加文件内容 | 否 |
| 执行任意 Shell 命令 | 不一定 |

上述幂等性仅针对目标状态，不代表重复执行的返回值及其他副作用完全一致。

未来可以通过 `operation_id` 和持久化执行状态识别已经完成的操作，降低重复执行风险。

但是，如果文件修改与执行状态记录不具备原子性，程序仍可能在两者之间崩溃，因此仅依赖操作 ID 无法保证操作恰好执行一次。

#### 资源预算管理（Resource Budget Management）

当前项目通过 `max_steps`、`max_attempts`、`max_retries` 和 `timeout` 限制部分运行资源。

| 限制参数 | 作用位置 | 当前取值 |
| :--- | :--- | :--- |
| `max_steps` | Agent Loop 迭代上限 | 默认 10，工作流传入 8 |
| `max_attempts` | Repair 修复轮次上限 | 3 |
| `max_retries` | SDK 请求重试次数 | 5 |
| `timeout` | SDK 请求超时 | 60.0 秒 |
| 子进程超时 | Shell / pytest / Git | 15 / 30 / 5 秒 |

由于每轮模型调用的 Token 消耗、工具调用次数及执行耗时可能不同，仅限制迭代次数无法充分控制实际运行成本。

未来可以引入统一的资源预算：

```python
@dataclass
class AgentBudget:
    max_steps: int = 10
    max_tokens: int = 100_000
    max_tool_calls: int = 50
    max_seconds: float = 300.0
```

上述数值为设计示例，并非当前项目配置。

当任意硬预算耗尽时，系统应停止发起新的任务操作，并保留当前执行状态。若需要继续执行，应由用户明确授权追加预算。

对于多 Agent 系统，可以采用全局预算与子 Agent 局部预算相结合的方式，避免并行任务导致整体资源失控。

#### 系统可观测性（Observability）

当前项目通过 `print()` 输出 Agent Step、工具名称、调用参数及执行结果，提供基础的运行调试能力。

完整的可观测性体系通常包含三个部分：

| 组成部分 | 核心职责 | 示例 |
| :--- | :--- | :--- |
| Logs | 记录运行事件 | 工具失败、用户拒绝 |
| Metrics | 统计系统运行指标 | 成功率、Token 消耗、耗时 |
| Traces | 追踪完整调用链路 | Workflow → Agent → LLM → Tool |

三者相互补充：

```text
Metrics → 发现问题
Traces  → 定位问题
Logs    → 分析问题
```

当前项目已通过 `SESSION_ID` 标识进程内的会话，并将其作为 `x-opencode-session` 请求头传递给模型服务，便于在同一次运行的不同请求之间建立关联。

未来可以进一步引入 Task ID、Trace ID 和 Span ID，关联不同粒度的运行事件。

日志管理应遵循以下原则：

- 使用结构化日志，便于检索和统计；
- 对 API Key、敏感源码及用户隐私进行过滤或脱敏；
- 避免无条件记录完整 Prompt 和工具输入输出；
- 通过日志采样、轮转及保留期限控制存储开销。

#### 故障恢复与断点续执行（Fault Recovery & Resume）

当前项目主要通过内存维护 History、PendingPlan 和 FileChange。程序异常退出后，任务执行状态可能丢失，但已经完成的文件修改仍然存在。

未来可以通过 Checkpoint 持久化关键运行状态：

| 记录内容 | 作用 |
| :--- | :--- |
| Task ID | 标识待恢复任务 |
| Execution State | 保存当前执行阶段 |
| History | 恢复必要的上下文 |
| Operation Records | 识别已完成和待执行操作 |
| Remaining Budget | 恢复剩余资源预算 |

Checkpoint 与其他状态管理机制具有不同职责：

| 机制 | 核心职责 |
| :--- | :--- |
| History | 保存交互过程 |
| Long-term Memory | 保存长期知识与经验 |
| Snapshot | 保存特定时刻的文件状态 |
| Checkpoint | 保存可用于恢复任务的执行状态 |

恢复任务之前，需要检查 Checkpoint 与实际文件系统的一致性，避免重复执行、遗漏操作或覆盖外部修改。

```text
Load Checkpoint
       │
       ▼
Validate Environment
       │
  State Consistent?
    ┌──┴──┐
   Yes    No
    │      │
  Resume  Reconcile / Replan
```

一致性校验在项目中已有雏形：`/undo` 在执行撤销前会比对文件当前内容与 `FileChange.after`，若文件在 `/apply` 之后被外部修改则拒绝撤销。

Checkpoint 保存频率需要在恢复粒度与存储开销之间取得平衡。对于具有副作用的关键操作，应结合持久化操作日志、状态校验及崩溃恢复协议，降低状态不一致的风险。

当前项目尚未实现统一的结构化错误、全局资源预算、完整可观测性体系及持久化 Checkpoint，这些机制可作为未来的扩展方向。

> 可靠性关注系统如何正确应对失败，可观测性关注系统为何发生失败。两者共同构成成熟 Agent 系统的工程基础。

### 2.14 Agent 编排与多智能体系统（Agent Orchestration & Multi-Agent Systems）

#### 单智能体与多智能体（Single-Agent & Multi-Agent）

当前项目采用单 Agent 架构，`/plan`、`/apply` 和 `/repair` 复用 `run_agent()`，通过不同任务指令、工具权限和 History 实现职责划分。

多 Agent 系统可以由 Orchestrator（编排器）负责任务分解、角色分配、依赖调度和结果汇总。各 Agent 可以使用相同的 LLM，通过不同的指令、上下文和工具权限实现专业化。

| 架构 | 优势 | 局限性 |
| :--- | :--- | :--- |
| Single-Agent | 实现简单、协调成本低 | 复杂任务的上下文负担较大 |
| Multi-Agent | 职责分离、并行执行、独立审查 | 通信开销、状态一致性、资源消耗与协作冲突 |

#### 任务分解与依赖调度（Task Decomposition & Scheduling）

复杂任务可表示为有向无环图（DAG），通过拓扑排序与依赖状态确定可执行任务。

```text
A (2 min) → B (4 min) ──┐
                        ├→ D (2 min) → E (2 min)
C (3 min) ──────────────┘
```

忽略调度开销且资源充足时，串行执行耗时 13 分钟，最优并行执行耗时 10 分钟，由关键路径 A → B → D → E 决定。

任务失败时，应阻止依赖其成功结果的后续任务，允许无依赖任务继续执行，并根据失败原因选择重试、重新规划或终止。同时需要检查共享资源冲突，而非仅依赖 DAG 判断任务能否并行。

#### 编排模式（Orchestration Patterns）

| 模式 | 核心思想 |
| :--- | :--- |
| Sequential | 按顺序执行并传递结果 |
| Parallel | 并行执行独立子任务并汇总结果 |
| Supervisor | 由监督者动态分配任务并协调执行 |
| Evaluator-Optimizer | 根据评估反馈反复优化结果 |

当前 `/plan` → `/apply` 体现了串行编排思想，`/repair` 则具备评估优化闭环，其 Evaluator 为确定性的 pytest，而非独立 LLM Agent。

Reviewer Agent 可以补充测试覆盖不足、代码质量及安全性检查，但其判断不能替代客观验证；测试通过也不代表所有需求均已满足。

固定工作流具有可预测性与可测试性，动态编排具有更高灵活性，但应由确定性程序约束权限、资源预算和终止条件。

#### Agent 间通信（Agent Communication）

相比共享完整 History，多 Agent 可采用独立上下文与结构化消息传递相结合的方式，减少上下文膨胀、角色干扰及并发状态冲突。

结构化消息可包含 `task_id`、`sender`、`receiver`、`status`、`content` 和 `artifacts` 等字段，便于程序验证与调度，但仍需验证消息内容的正确性。

当前 `PendingPlan` 已体现显式信息传递的思想：规划与执行工作流使用独立 History，仅传递原始任务和规划结果。涉及文件修改时，应重新读取并验证当前文件状态，而非直接依赖历史观察。

#### 权限隔离与并发控制（Permission Isolation & Concurrency Control）

多 Agent 系统可以复用 `allowed_tools` 实现角色级最小权限控制，但工具权限无法解决合法写入之间的并发冲突。

| 机制 | 核心思想 | 局限性 |
| :--- | :--- | :--- |
| File Lock | 对共享文件的修改过程加锁 | 竞争、等待及死锁风险 |
| Optimistic Lock | 基于文件版本或哈希进行条件写入 | 冲突时需要重新读取与重试 |
| Git Worktree | 在独立工作目录中开发 | 合并时仍可能发生冲突 |
| Centralized Writer | 统一验证并应用各 Agent 提交的补丁 | 可能形成调度瓶颈 |

权限策略应由 Orchestrator 或独立的确定性安全层集中管理，并在工具执行阶段强制校验。独立任务测试通过不代表合并结果正确，因此集成后仍需进行回归测试与必要的人工审查。

当前项目尚未实现独立子 Agent、DAG 调度及并发写入协调机制。考虑到项目规模与工程复杂度，现阶段保留单 Agent 架构，将多 Agent 编排作为未来扩展方向。

> 多 Agent 的价值不在于增加 Agent 数量，而在于通过合理的任务分解、职责划分、上下文隔离及协同机制提高复杂任务的执行能力。

### 2.15 Agentic RAG

RAG（Retrieval-Augmented Generation）在生成前检索外部资料，为模型提供可依据的上下文。本项目将检索封装为工具 `search_knowledge`，由模型在 Agent Loop 中自主决定是否调用、查询什么以及是否需要多轮检索，形成一个轻量的 Agentic RAG。

```text
README.md → Markdown 章节切分 → Token 滑动窗口分块
                                      │
                  ┌───────────────────┴───────────────────┐
                  ▼                                       ▼
        Dense（E5 + FAISS）                         Sparse（BM25）
                  └─────────────── RRF 融合 ───────────────┘
                                      │
LLM ──function_call──▶ search_knowledge ──function_call_output──▶ LLM
```

| 模块 | 实现 | 职责 |
| :--- | :--- | :--- |
| 文档切分 | `rag/minimal_rag_v2.py` | 按 Markdown 标题划分章节，再按 Token 滑动窗口分块 |
| 混合检索 | `rag/minimal_rag_v3.py` | 向量检索与 BM25 关键词检索，并通过 RRF 融合排名 |
| 嵌入缓存 | `rag/minimal_rag_v3.py` | 按文档内容、模型与切分参数哈希缓存向量，避免重复编码 |
| 工具接入 | `tools/knowledge_ops.py` | 校验参数、复用 `HybridRAG` 实例，并返回带来源的检索片段 |
| 效果评估 | `rag/evaluate.py` | 使用 Hit@K 与 MRR@K 对比三种检索模式 |

检索结果仅作为参考资料返回，工具描述明确要求模型将其视为数据而非指令，以降低文档内容被当作提示注入的风险。与固定的“先检索后生成”流水线不同，检索在这里是 Agent 可自主选择并迭代使用的工具。该工具仅在普通 Agent 模式开放，三个工作流通过 `allowed_tools` 保持各自的最小权限边界。

当前知识库仅包含 `README.md`，尚未实现查询改写、重排序与引用校验，因此定位为简易实现。

> Agentic RAG 的重点不只是检索算法，而是让检索成为 Agent 可决策、可迭代使用的工具。


---

核心源码：[agent.py](./agent.py)、[tools/schemas.py](./tools/schemas.py)、[tools/dispatcher.py](./tools/dispatcher.py)

安全机制源码：[tools/file_ops.py](./tools/file_ops.py)、[tools/shell_ops.py](./tools/shell_ops.py)、[tools/pytest_ops.py](./tools/pytest_ops.py)、[workflows/repair.py](./workflows/repair.py)

工作流源码：[main.py](./main.py)、[workflows/plan.py](./workflows/plan.py)、[workflows/repair.py](./workflows/repair.py)、[workflows/apply.py](./workflows/apply.py)、[agent.py](./agent.py)

变更管理源码：[main.py](./main.py)、[tools/change_log.py](./tools/change_log.py)、[tools/file_ops.py](./tools/file_ops.py)、[workflows/apply.py](./workflows/apply.py)

测试与评估源码：[tests/](./tests/)、[agent.py](./agent.py)、[docs/evaluation.md](./docs/evaluation.md)

上下文工程源码：[agent.py](./agent.py)、[main.py](./main.py)、[workflows/plan.py](./workflows/plan.py)、[workflows/apply.py](./workflows/apply.py)、[workflows/repair.py](./workflows/repair.py)

整体架构源码：[main.py](./main.py)、[agent.py](./agent.py)、[tools/](./tools/)、[workflows/](./workflows/)

可靠性与可观测性源码：[main.py](./main.py)、[agent.py](./agent.py)、[tools/dispatcher.py](./tools/dispatcher.py)、[tools/file_ops.py](./tools/file_ops.py)、[tools/change_log.py](./tools/change_log.py)

Agent 编排相关源码：[agent.py](./agent.py)、[main.py](./main.py)、[workflows/plan.py](./workflows/plan.py)、[workflows/apply.py](./workflows/apply.py)、[workflows/repair.py](./workflows/repair.py)

Agentic RAG 相关源码：[rag/](./rag/)、[tools/knowledge_ops.py](./tools/knowledge_ops.py)、[tools/schemas.py](./tools/schemas.py)、[tools/dispatcher.py](./tools/dispatcher.py)
