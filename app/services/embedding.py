"""Embedding 客户端。

- `stub`：由文本哈希播种的确定性向量，离线联调用，不产生真实语义；
- `dashscope`：阿里云百炼 text-embedding 系列。

维度必须与 Qdrant collection 一致；换模型/维度时需重建 collection。
"""

from __future__ import annotations

import hashlib

import numpy as np

from app.settings import get_settings

DASHSCOPE_URL = (
    "https://dashscope.aliyuncs.com/api/v1/services/embeddings/"
    "text-embedding/text-embedding"
)


class Embedder:
    def __init__(
        self,
        provider: str,
        model: str,
        dim: int,
        api_key: str = "",
    ) -> None:
        self.provider = provider
        self.model = model
        self.dim = dim
        self.api_key = api_key

    def embed_many(self, texts: list[str]) -> list[list[float]]:
        if self.provider == "stub":
            return self._stub(texts)
        if self.provider == "dashscope":
            return self._dashscope(texts)
        raise ValueError(f"unknown embedding provider: {self.provider}")

    def _stub(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            seed = int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:8], "big")
            rng = np.random.default_rng(seed)
            vec = rng.standard_normal(self.dim)
            norm = float(np.linalg.norm(vec)) or 1.0
            vectors.append((vec / norm).tolist())
        return vectors

    def _dashscope(self, texts: list[str]) -> list[list[float]]:
        import httpx

        if not self.api_key:
            raise RuntimeError("DASHSCOPE_API_KEY 为空，无法使用 dashscope embedding")

        vectors: list[list[float]] = []
        batch_size = 10  # 百炼单次上限较小，保守取值
        with httpx.Client(timeout=60.0) as client:
            for start in range(0, len(texts), batch_size):
                batch = texts[start : start + batch_size]
                response = client.post(
                    DASHSCOPE_URL,
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": self.model,
                        "input": {"texts": batch},
                        "parameters": {"dimension": self.dim, "text_type": "document"},
                    },
                )
                response.raise_for_status()
                payload = response.json()
                vectors.extend(
                    item["embedding"] for item in payload["output"]["embeddings"]
                )
        return vectors


def get_embedder() -> Embedder:
    settings = get_settings()
    return Embedder(
        provider=settings.embedding_provider,
        model=settings.embedding_model,
        dim=settings.embedding_dim,
        api_key=settings.dashscope_api_key,
    )
