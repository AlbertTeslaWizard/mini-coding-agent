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

---

核心源码：[agent.py](./agent.py)
