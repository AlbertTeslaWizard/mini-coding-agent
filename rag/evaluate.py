from rag.minimal_rag_v3 import HybridRAG, PROJECT_ROOT

BENCHMARK = [
    (
        "如何撤销已经修改过的文件？",
        "撤销操作使用方法",
    ),
    (
        "如何防止撤销操作覆盖用户的外部修改？",
        "安全撤销机制",
    ),
    (
        "为什么使用 Fake Client 进行测试？",
        "依赖注入与模拟测试",
    ),
    (
        "Agent 的上下文长度为什么会不断增长？",
        "上下文增长"
    ),
    (
        "Agent 如何在程序异常退出后恢复服务？",
        "故障恢复与断点续执行",
    )
]

def evaluate(rag, benchmark, mode, top_k = 5):
    hits = 0 
    reciprocal_rank = 0.0

    for query, relevant_section in benchmark:
        results = rag.retrieve(
            query,
            top_k = top_k,
            mode = mode
        )

        for rank, (doc, _) in enumerate(results, start = 1):
            if relevant_section in doc.section:
                hits += 1
                reciprocal_rank += 1.0 / rank
                break

    return {
        f"Hit@{top_k}" : hits / len(benchmark),
        f"MRR@{top_k}" : reciprocal_rank / len(benchmark)
    }

if __name__ == '__main__':
    rag = HybridRAG(PROJECT_ROOT / "README.md")

    for mode in ["dense", "sparse", "hybrid"]:
        metrics = evaluate(rag, BENCHMARK, mode)
        print(mode, metrics)