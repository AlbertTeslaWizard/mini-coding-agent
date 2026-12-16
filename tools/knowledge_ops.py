import hashlib
from functools import lru_cache
from pathlib import Path 

PROJECT_ROOT = Path(__file__).resolve().parents[1]

@lru_cache(maxsize = 1)
def get_rag(document_hash):
    from rag.minimal_rag_v3 import HybridRAG

    return HybridRAG(PROJECT_ROOT / "README.md")

def search_knowledge(query, top_k = 3):
    if not query.strip():
        return "Error: Empty query"

    if not 1 <= top_k <= 10:
        return "Error: top_k must be between 1 and 10"

    path = PROJECT_ROOT / "README.md"

    document_hash = hashlib.sha256(
        path.read_bytes()
    ).hexdigest()

    rag = get_rag(document_hash)

    results = rag.retrieve(
        query,
        top_k=top_k,
        mode="hybrid",
    )

    if not results:
        return "No relevant documents found."

    return "\n\n".join(
        f"[{doc.id}] Score: {score:.4f}\n"
        f"Source: {doc.source} > {doc.section}\n"
        f"{doc.text}"
        for doc, score in results 
    )