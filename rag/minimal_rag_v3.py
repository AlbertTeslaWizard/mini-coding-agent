import hashlib
import json
import os
import re
import sys
from dataclasses import asdict
from pathlib import Path

# huggingface_hub 在 import 时就会读取该变量，必须在 sentence_transformers 之前设置，
# 否则仍会访问不可达的 huggingface.co，模型加载时卡住。
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")

import faiss
import numpy as np
from rank_bm25 import BM25Okapi
from sentence_transformers import SentenceTransformer

# 直接运行脚本时 sys.path[0] 是 rag/ 而不是项目根目录，
# 把项目根目录加入 sys.path 后才能 import rag 包。
_PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from rag.minimal_rag_v2 import (
    PROJECT_ROOT,
    Document,
    MinimalRAG,
    load_documents,
)

MODEL_NAME = "intfloat/multilingual-e5-small"
CACHE_DIR = PROJECT_ROOT / ".rag_cache"

def get_cache_key(path, chunk_size, overlap):
    config = {
        "source": str(path.resolve()),
        "model": MODEL_NAME,
        "chunk_size": chunk_size,
        "overlap": overlap,
        "version": 1
    }

    hasher = hashlib.sha256()
    hasher.update(path.read_bytes())
    hasher.update(json.dumps(config, sort_keys=True).encode())

    return hasher.hexdigest()

def load_or_build(path, encoder, chunk_size, overlap):
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    key = get_cache_key(path, chunk_size, overlap)
    cache_path = CACHE_DIR / f"{key}.npz"

    # 1. Cache Hit
    if cache_path.exists():
        print("Loading cached embeddings...")

        with np.load(cache_path, allow_pickle=False) as data:
            documents = [
                Document(**item)
                for item in json.loads(data["documents"].item())
            ]
            embeddings = data["embeddings"]

        return documents, embeddings

    # 2. Cache Miss
    print("Building embeddings...")

    documents = load_documents(
        path,
        encoder.tokenizer,
        chunk_size,
        overlap,
    )

    if not documents:
        raise ValueError("Knowledge base is empty")

    embeddings = encoder.encode(
        [f"passage: {d.section}\n{d.text}" for d in documents],
        normalize_embeddings = True,
        show_progress_bar = True, 
    )

    embeddings = np.asarray(embeddings, dtype=np.float32)

    # 3. Save Cache
    np.savez(
        cache_path,
        documents = json.dumps(
            [asdict(d) for d in documents],
            ensure_ascii=False, 
        ),
        embeddings=embeddings,
    )

    return documents, embeddings

def tokenize(text):
    return re.findall(
        r"[a-zA-Z_][a-zA-Z_0-9]*|\d+|[\u4e00-\u9fff]",
        text.lower(),
    )

def rrf(rankings, k=60):
    scores = {}

    for ranking in rankings:
        for rank, (doc_index, _) in enumerate(ranking, start = 1):
            scores[doc_index] = (
                scores.get(doc_index, 0.0) + 1.0 / (k + rank)
            )

    return sorted(
        scores.items(),
        key = lambda item: (-item[1], item[0])
    )

class DenseRetriever:
    def __init__(self, embeddings):
        # 输入的数组在内存中以 C 语言风格连续存储（faiss C++ 编写的高性能向量检索库)
        embeddings = np.ascontiguousarray(
            embeddings,
            dtype=np.float32 
        )

        dimension = embeddings.shape[1]

        self.index = faiss.IndexFlatIP(dimension)
        self.index.add(embeddings)

    def search(self, query_embedding, top_k):
        query_embedding = np.ascontiguousarray(
            query_embedding,
            dtype=np.float32,
        ).reshape(1, -1)

        top_k = min(top_k, self.index.ntotal)
        scores, indices = self.index.search(
            query_embedding,
            top_k, 
        )

        # FAISS 返回形状(查询数量, top_k)
        return [
            (int(i), float(score))
            for i, score in zip(indices[0], scores[0])
        ]

class SparseRetriever:
    def __init__(self, documents):
        corpus = [
            tokenize(f"{doc.section}\n{doc.text}")
            for doc in documents
        ]

        self.token_sets = [set(tokens) for tokens in corpus]
        self.bm25 = BM25Okapi(corpus)

    def search(self, query, top_k):
        tokens = tokenize(query)
        scores = self.bm25.get_scores(tokens)

        query_terms = set(tokens)
        indices = [
            i for i in np.argsort(-scores, kind="stable")
            if query_terms & self.token_sets[i]
        ][:top_k]

        return [
            (int(i), float(scores[i]))
            for i in indices
        ]

class HybridRAG(MinimalRAG):
    def __init__(self, path, chunk_size=256, overlap=32):
        print(f"Loading model {MODEL_NAME}...", flush=True)
        try:
            # 本地已缓存时完全离线加载，避免访问 Hub 造成卡顿或限流。
            self.encoder = SentenceTransformer(
                MODEL_NAME,
                device="cpu",
                local_files_only=True,
            )
        except OSError:
            print("Model not in local cache, downloading...", flush=True)
            self.encoder = SentenceTransformer(
                MODEL_NAME,
                device="cpu",
            )

        self.documents, self.embeddings = load_or_build(
            Path(path),
            self.encoder,
            chunk_size,
            overlap
        )

        self.dense = DenseRetriever(self.embeddings)
        self.sparse = SparseRetriever(self.documents)

    def retrieve(self, query, top_k = 3, threshold = None, *, mode = "hybrid", candidate_k = 20,):
        if top_k <= 0 or candidate_k <= 0:
            raise ValueError("Invalid top_k or candidate_k")

        if mode not in {"dense", "sparse", "hybrid"}:
            raise ValueError("Unknown retrieval mode")

        if threshold is not None and mode != "dense":
            raise ValueError("Threshold is only supported in dense mode")

        candidate_k = max(candidate_k, top_k)

        dense_results = []
        sparse_results = []

        # 1. Dense Retrieval
        if mode in {"dense", "hybrid"}:
            query_embedding = self.encoder.encode(
                f"query: {query}",
                normalize_embeddings = True,
            )

            dense_results = self.dense.search(
                query_embedding,
                candidate_k,
            )

        # 2. Sparse Retrieval
        if mode in {"sparse", "hybrid"}:
            sparse_results = self.sparse.search(
                query,
                candidate_k,
            )

        # 3. Ranking Fusion
        if mode == "dense":
            results = dense_results

            if threshold is not None:
                results = [
                    (i, score)
                    for i, score in results
                    if score >= threshold
                ]

        elif mode == "sparse":
            results = sparse_results

        else:
            results = rrf([
                dense_results,
                sparse_results,
            ])

        # 4. Return Documents
        return [
            (self.documents[i], score)
            for i, score in results[:top_k]
        ]


if __name__ == '__main__':
    rag = HybridRAG(PROJECT_ROOT / "README.md")

    while True:
        query = input("\nYou > ").strip()

        if query.lower() in {"exit", "quit"}:
            break

        if not query:
            continue

        for mode in ["dense", "sparse", "hybrid"]:
            print(f"\n=== {mode.upper()} ===")

            results = rag.retrieve(
                query,
                top_k = 3,
                mode = mode,
            )

            for doc, score in results:
                print(f"[{doc.id}] Score: {score:.4f}")
                print(f"Source: {doc.section}")
                print(doc.text[:150])
