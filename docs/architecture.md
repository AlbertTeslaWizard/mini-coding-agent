# Mini Coding Agent 架构图

> 目标：用几张图把握全局。项目约 900 行 Python，核心是 **一个 REPL + 一个 Agent 循环 + 8 个工具 + 3 个工作流**。
> 阅读顺序建议：`main.py` → `agent.py` → `tools/schemas.py` → `tools/dispatcher.py` → `tools/file_ops.py` → `workflows/` → `tests/`。

---

## 1. 一张图看懂

```text
                             ┌─────────────────────────────────────────┐
                             │            User (terminal)              │
                             │  chat | /plan | /apply | /undo | ...    │
                             └───────────────────┬─────────────────────┘
                                                 │
                             ┌───────────────────▼─────────────────────┐
                             │              main.py  (REPL)            │
                             │  会话状态: pending_plan · apply_changes  │
                             └───┬───────────┬───────────┬─────────┬───┘
                                 │           │           │         │
                    plain text   │      /plan│    /apply │  /repair│   /diff /undo /help
                                 │           │           │         │
                                 │      ┌────▼───┐  ┌────▼───┐ ┌───▼────┐
                                 │      │ plan.py│  │apply.py│ │repair.py│
                                 │      │readonly│  │reviewed│ │test→fix│
                                 │      └────┬───┘  └────┬───┘ └───┬────┘
                                 │           │           │         │
                                 └───────────┴─────┬─────┴─────────┘
                                                   │
                                     ┌─────────────▼─────────────┐
                                     │       agent.run_agent     │
                                     │   loop ≤ 8 / 10 steps     │
                                     │  ┌─────────────────────┐  │
                                     │  │ call_model  ⟷ LLM   │  │
                                     │  │ execute_tool ⟷ 工具 │  │
                                     │  └─────────────────────┘  │
                                     └─────────────┬─────────────┘
                                                   │
                          ┌────────────────────────▼─────────────────────────┐
                          │            tools/  (schema + dispatcher)         │
                          └───┬──────────┬──────────┬──────────┬─────────────┘
                              │          │          │          │
                       file_ops.py  shell_ops.py  pytest_ops.py  change_log.py
                       read/list    白名单命令     pytest 子进程   FileChange 日志
                       search/edit  +人工确认     +人工确认      → /undo
                       write/delete
                              │          │          │
                     ┌────────▼───┐  ┌───▼────┐  ┌──▼──────────┐
                     │ workspace  │  │  git   │  │ subprocess  │
                     │ files      │  │ /diff  │  │ pwd/ls/git  │
                     └────────────┘  └────────┘  └─────────────┘
```

三条主线：

1. **普通对话**：`main.py` → `run_agent`，8 个工具全开，`history` 跨轮次保留，最多 10 步。
2. **计划-执行**：`/plan` 只读规划 → 存 `PendingPlan` → `/apply` 用受限工具集执行，每次写盘都要人工 `y`，拒绝即停；改动写入 `FileChange` 日志供 `/undo`。
3. **修复闭环**：`/repair` 先跑测试，失败才进入 Agent，改完由工作流复测，最多 3 轮；Agent 被禁止编辑 `tests/`。

---

## 2. 分层与模块依赖

```mermaid
flowchart TB
    subgraph L1["① 交互层 · main.py"]
        REPL["REPL 循环<br/>input() → 命令路由 → 打印 Agent 答案"]
        STATE["进程内会话状态<br/>pending_plan · apply_changes"]
    end

    subgraph L2["② 编排层 · workflows/"]
        PLAN["plan.py<br/>只读规划"]
        APPLY["apply.py<br/>执行已审计划"]
        REPAIR["repair.py<br/>测试 → 修复 → 复测"]
    end

    subgraph L3["③ 代理内核 · agent.py"]
        LOOP["run_agent()<br/>ReAct 式工具循环"]
        CALL["call_model()<br/>Responses API 调用"]
    end

    subgraph L4["④ 工具层 · tools/"]
        SCHEMA["schemas.py<br/>8 个工具 JSON Schema"]
        DISP["dispatcher.py<br/>工具名 → 函数路由"]
        FILE["file_ops.py<br/>read/list/search/edit/write/delete"]
        SHELL["shell_ops.py<br/>只读命令白名单"]
        PYTEST["pytest_ops.py<br/>pytest 子进程"]
        LOG["change_log.py<br/>FileChange + undo"]
        GIT["git_ops.py<br/>/diff"]
    end

    subgraph L5["⑤ 外部环境"]
        LLM["OpenCode 网关<br/>deepseek-v4.1-flash"]
        FS["项目工作区文件"]
        GITCLI["git CLI"]
        PROC["子进程<br/>pytest · pwd · ls · git status"]
    end

    REPL --> STATE
    REPL --> PLAN & APPLY & REPAIR
    REPL -->|普通文本| LOOP
    PLAN & APPLY & REPAIR --> LOOP
    LOOP --> CALL --> LLM
    LOOP --> DISP
    SCHEMA -.->|过滤后作为 tools 传给模型| CALL
    DISP --> FILE & SHELL & PYTEST
    FILE --> FS
    FILE --> LOG
    LOG -.->|撤销| STATE
    REPL --> GIT --> GITCLI
    SHELL & PYTEST --> PROC
```

依赖方向是单向的：`main → workflows → agent → tools → 标准库/外部进程`。
`workflows/` 不直接实现文件操作，`tools/` 不知道 Agent 的存在。

---

## 3. REPL 命令路由

```mermaid
flowchart TD
    START([python main.py]) --> INIT["创建 OpenAI client<br/>api_key = OPENCODE_API_KEY<br/>base_url = opencode.ai"]
    INIT --> IN[/"input: You >"/]
    IN --> Q{"命令?"}

    Q -->|"exit / quit"| END([退出])
    Q -->|"/help"| H["打印帮助"] --> IN
    Q -->|"/diff"| D["get_git_diff()<br/>git status --short + diff HEAD"] --> IN
    Q -->|"/undo"| U{"apply_changes 非空?"}
    U -->|否| IN
    U -->|是| U2["校验路径仍在项目内 + 文件字节未被改过<br/>恢复 before 或删除新建文件"] --> IN

    Q -->|"/plan task"| P["plan_workflow: 只读工具, ≤8 步"]
    P --> P2{"答案有效?<br/>非空 · 非 No final response · 非 Error:"}
    P2 -->|是| P3["pending_plan = PendingPlan(task, text)"] --> IN
    P2 -->|否| IN

    Q -->|"/apply"| A{"pending_plan 存在?"}
    A -->|否| IN
    A -->|是| A2["先取出并清空 pending_plan<br/>apply_workflow(写工具 + 拒绝即停)"]
    A2 --> A3["每个写操作成功后追加 FileChange"] --> IN

    Q -->|"/repair task"| R["repair_workflow<br/>见第 6 节"] --> IN
    Q -->|普通文本| C["run_agent: 全部 8 个工具<br/>history 跨轮次复用, ≤10 步"] --> IN
```

要点：`pending_plan` 和 `apply_changes` 只活在 `main()` 的循环里，进程退出即丢失。
`/apply` 在真正执行前就清空 `pending_plan`，避免同一个计划被重复应用。

---

## 4. 一次 Agent 循环的时序

```mermaid
sequenceDiagram
    autonumber
    participant U as 用户
    participant M as main.py
    participant W as workflow
    participant A as agent.run_agent
    participant L as LLM · Responses API
    participant T as dispatcher / 工具

    U->>M: 任务或命令
    M->>W: 构造 instruction（可选）
    W->>A: task, history, max_steps,<br/>allowed_tools, blocked_edit_dirs, changes
    A->>A: history.append({role: user, content: task})

    loop 最多 max_steps 轮
        A->>L: responses.create(history, 过滤后的 tools)
        L-->>A: output[]（可能含 function_call）
        A->>A: history.extend(output)

        alt 没有 function_call
            A-->>W: output_text 或 "No final response"
        else 有 function_call
            loop 本轮每个工具调用
                A->>A: 再检查一次 allowed_tools
                A->>T: execute_tool(name, arguments)
                opt 写文件 / 跑测试 / 跑命令
                    T->>U: 打印 diff 或预览，等待 y/N
                    U-->>T: y 或 n
                end
                T-->>A: 结果字符串（OK / Error / 被拒绝）
                A->>A: history.append(function_call_output)
                opt apply 且结果 == 用户拒绝
                    A-->>W: "Apply stopped: ..."
                end
            end
        end
    end
    A-->>W: "Error: Maximum agent steps exceeded"
    W-->>M: 最终答案
    M-->>U: Agent > ...
```

关键设计：

- **工具权限双重校验**：`call_model` 只把 `allowed_tools` 的 schema 发给模型；`run_agent` 收到调用后再检查一次，防止模型越权调用。
- **会话 ID**：进程级 `ses_<uuid>`，通过 `x-opencode-session` 请求头发给网关。
- **循环终止**：模型不再请求工具、达到 `max_steps`、或 `/apply` 遇到用户拒绝。
- **工具失败不抛异常**：`dispatcher` 捕获所有异常并转成 `Error: ...` 字符串回灌模型，让模型自己纠错。

---

## 5. 四个入口的策略对比

| 维度 | 普通对话 | `/plan` | `/apply` | `/repair` |
| --- | --- | --- | --- | --- |
| 编排 | 直接 `run_agent` | `workflows/plan.py` | `workflows/apply.py` | `workflows/repair.py` |
| 可用工具 | 全部 8 个 | `list_dir` `search_files` `read_file` | `list_dir` `search_files` `read_file` `edit_file` `write_file` `delete_file` | `read_file` `list_dir` `search_files` `edit_file`（`tests/` 禁写） |
| `max_steps` | 10 | 8 | 8 | 每次尝试 8，最多 3 次 |
| `history` | 跨轮次累积 | 每次全新 | 每次全新 | 首次全新，后续尝试共享 |
| 写盘 | 允许，需确认 | 禁止 | 允许，需确认 | 允许，需确认；不能碰 `tests/` |
| 拒绝语义 | 返回错误给模型 | — | **立即停止整个 apply** | 返回错误给模型 |
| 改动记账 | 否 | 否 | **是**（`FileChange` → `/undo`） | 否 |
| 测试 | 模型可主动跑（需确认） | 禁止 | 禁止 | **工作流在 Agent 外跑** |

```mermaid
flowchart LR
    subgraph READ["只读"]
        R1[read_file]
        R2[list_dir]
        R3[search_files]
    end
    subgraph WRITE["写盘（均需人工 y）"]
        W1[edit_file]
        W2[write_file]
        W3[delete_file]
    end
    subgraph EXEC["执行（均需人工 y）"]
        E1[run_tests]
        E2[run_shell]
    end

    CHAT["普通对话"] --> READ & WRITE & EXEC
    PLAN["/plan"] --> READ
    APPLY["/apply"] --> READ & WRITE
    REPAIR["/repair Agent"] --> READ & W1
```

> `/repair` 故意不把 `run_tests` 交给模型：测试节奏由工作流控制，模型只负责定位和改代码。
> 模型如果主动要求跑测试，`/plan` 和 `/apply` 会因 tool 不在白名单而得到 `Error: Tool ... is not allowed`。

---

## 6. `/repair` 修复闭环

```mermaid
flowchart TD
    S(["/repair task"]) --> T1["run_tests()<br/>人工确认后 pytest -q tests"]
    T1 --> E1{"解析退出码"}

    E1 -->|无法解析| X1["停止: 无法运行测试"]
    E1 -->|0| X2["停止: 测试已全部通过<br/>要求先补一个失败回归测试"]
    E1 -->|≠0 且 ≠1| X3["停止: pytest 基础设施错误"]

    E1 -->|1| L["attempt = 1 .. 3"]
    L --> AG["run_agent<br/>history 跨尝试共享<br/>禁止编辑 tests/"]
    AG --> S1{"步数超限?"}
    S1 -->|是| X4["停止: Agent step limit exceeded"]
    S1 -->|否| T2["run_tests() 复测"]

    T2 --> E2{"退出码"}
    E2 -->|0| OK(["成功: 返回 Agent 摘要 + 测试结果"])
    E2 -->|≠0 且 ≠1| X5["停止: pytest 异常"]
    E2 -->|1| MORE{"还有重试次数?"}
    MORE -->|是| L
    MORE -->|否| X6["失败: 返回最后一次测试结果"]
```

注意：`/repair` 的修改**不写入** `apply_changes`，因此 `/undo` 不能撤销修复改动；回退依赖 git（`/diff` 查看，外部 `git checkout`）。

---

## 7. 安全闸门（纵深防御）

| 层 | 检查 | 代码位置 |
| --- | --- | --- |
| 工具可见性 | 只把 `allowed_tools` 的 schema 交给模型 | `agent.call_model` |
| 调用复核 | 模型返回的调用名再查一次白名单 | `agent.run_agent` |
| 路径围栏 | `resolve()` 后必须 `is_relative_to(项目根)` | `file_ops` 所有文件操作 |
| 目录禁写 | `blocked_edit_dirs`（`/repair` 传 `tests`） | `file_ops.edit_file` |
| 文件类型 | 后缀白名单 `.py` `.md` `.txt` | `read/edit/write/delete` |
| 大小限制 | 读取 10,000 字符；编辑 1 MB；新建 100 KB | `file_ops` |
| 内容约束 | `old_string` 必须唯一；`write_file` 不覆盖；`delete_file` 拒绝符号链接 | `file_ops` |
| 并发改动 | 确认前后比较原始字节，改动过就拒绝 | `edit_file` / `delete_file` |
| 人工确认 | 每次写盘、跑测试、跑命令都要 `y` | `file_ops` / `pytest_ops` / `shell_ops` |
| 命令注入 | `shlex.split` + 精确白名单元组 + `shell=False` | `shell_ops` |
| 测试隔离 | 固定 `tests/`、禁符号链接、`PYTHONNOUSERSITE=1`、禁用插件自动加载、30s 超时 | `pytest_ops` |
| 撤销安全 | 目标仍在项目内、当前字节必须等于 `/apply` 后的字节，冲突时不删记录 | `change_log.undo_last_change` |

---

## 8. 关键数据结构

### `history`（Responses API 的输入数组）

```python
[
    {"role": "user", "content": "任务文本"},

    # 模型输出项原样回填，可能含 reasoning / message / function_call
    <response.output 中的 items>,

    # 工具结果由 agent 手动追加
    {
        "type": "function_call_output",
        "call_id": "call_xxx",
        "output": "OK: Updated calculator.py",   # 或 "Error: ..."
    },
]
```

### `PendingPlan`（`workflows/apply.py`）

```python
@dataclass(frozen=True)
class PendingPlan:
    task: str   # 用户原始任务
    text: str   # /plan 的完整回答
```

`/apply` 把 `task + text` 一起塞进新 prompt，所以执行阶段不依赖上一轮的 `history`。

### `FileChange`（`tools/change_log.py`）

```python
@dataclass(frozen=True)
class FileChange:
    path: Path
    before: bytes | None   # None = 由无到有（新建）
    after: bytes | None    # None = 由有到无（删除）
```

| 操作 | `before` | `after` | `/undo` 行为 |
| --- | --- | --- | --- |
| `edit_file` | 原字节 | 新字节 | 写回 `before` |
| `write_file` | `None` | 新字节 | 删除文件 |
| `delete_file` | 原字节 | `None` | 用 `"xb"` 重新创建 |

`FileChange` 只在 `/apply` 路径里收集；`undo_last_change` 成功后才 `pop()`，失败时保留记录以便重试。

---

## 9. 关键常量

| 项 | 值 | 位置 |
| --- | --- | --- |
| 模型 | `deepseek-v4.1-flash` | `agent.call_model` |
| 网关 | `https://opencode.ai/inference/go/openai/v1` | `main.main` |
| 必填环境变量 | `OPENCODE_API_KEY` | `main.main` |
| 步数上限 | 对话 10；工作流 8 | `main` / `workflows` |
| 修复尝试 | 3 | `repair.repair_workflow` |
| 超时 | shell 15s；pytest 30s；git 5s | `shell_ops` / `pytest_ops` / `git_ops` |
| 截断 | read 10k 字符；shell/test 输出保留末尾 10k；search 20 条；list 100 项 | `file_ops` / `shell_ops` / `pytest_ops` |
| 允许后缀 | `.py` `.md` `.txt` | `file_ops` |

---

## 10. 扩展指南

### 加一个工具

1. `tools/schemas.py`：追加 JSON Schema（`strict: True`，`additionalProperties: False`）。
2. `tools/dispatcher.py`：加一个 `elif item.name == ...` 分支。
3. 实现函数（文件类放 `file_ops.py`，进程类单独文件），返回字符串，**不要抛异常**。
4. 需要时把它加进各工作流的 `*_TOOLS` 集合；不加入则工作流默认不可见。
5. 在 `tests/` 补一个直接调用该函数的用例。

### 加一个工作流

1. 新建 `workflows/xxx.py`，定义工具白名单与 `run_agent(...)` 参数。
2. `main.py`：解析命令、调用工作流、打印答案；需要跨命令状态就在 `main()` 里加变量。
3. 想支持 `/undo` 就传 `changes=apply_changes`；想拒绝即停就传 `stop_on_file_change_rejection=True`。
4. 补工作流级测试：用 `SimpleNamespace` 伪造 `function_call`，monkeypatch `run_tests` / `input`。

### 加一个 REPL 命令

只用确定性的本地函数（如 `/diff`、`/undo`）时，直接 `main.py` 分支 + `continue`，不必经过模型。

---

## 11. 已知边界

- 普通对话拥有全部工具（含 `run_shell`、`run_tests`），安全性依赖工具内部检查和人工 `y`；没有整体沙箱。
- `write_file` 要求父目录已存在，不会自动 `mkdir`。
- `/apply` 中途拒绝会保留已批准改动并立即停止，这是刻意设计（防止模型继续扩大改动面）。
- `/repair` 的改动不进撤销日志；回退靠 git。
- `read_file` 只读前 10k 字符，没有分页/偏移参数，大文件需要靠 `search_files` 定位。
- 所有状态都在内存里，退出即丢；没有持久化会话。
