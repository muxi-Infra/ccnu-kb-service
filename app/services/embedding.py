"""Embedding 客户端。

三种后端：
- `stub`：文本哈希播种的确定性向量，离线联调用；
- `openai`：OpenAI 兼容的 `/embeddings` 接口（千问 AI 平台等，推荐）；
- `dashscope`：阿里云百炼原生接口（保留兼容）。

维度必须与 Qdrant collection 一致；换模型/维度时需 `--recreate` 重建。
"""

from __future__ import annotations

import hashlib
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

import httpx
import numpy as np

from app.settings import get_settings

DASHSCOPE_URL = (
    "https://dashscope.aliyuncs.com/api/v1/services/embeddings/"
    "text-embedding/text-embedding"
)

RETRY_STATUS = {429, 500, 502, 503, 504}


class Embedder:
    def __init__(
        self,
        provider: str,
        model: str,
        dim: int,
        api_key: str = "",
        base_url: str = "",
        batch_size: int = 10,
        concurrency: int = 4,
    ) -> None:
        self.provider = provider
        self.model = model
        self.dim = dim
        self.api_key = api_key
        self.base_url = base_url.rstrip("/") if base_url else ""
        self.batch_size = max(1, batch_size)
        self.concurrency = max(1, concurrency)

        self.total_tokens = 0
        self._lock = threading.Lock()
        self._client: httpx.Client | None = None

    # ------------------------------------------------------------------ 对外
    def embed_many(self, texts: list[str]) -> list[list[float]]:
        if self.provider == "stub":
            return self._stub(texts)
        if self.provider == "openai":
            return self._run_batches(texts, self._openai_batch)
        if self.provider == "dashscope":
            return self._run_batches(texts, self._dashscope_batch)
        raise ValueError(f"unknown embedding provider: {self.provider}")

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    # ------------------------------------------------------------- 通用调度
    def _run_batches(
        self, texts: list[str], fn: Callable[[list[str]], list[list[float]]]
    ) -> list[list[float]]:
        batches = [
            texts[i : i + self.batch_size]
            for i in range(0, len(texts), self.batch_size)
        ]
        if self.concurrency <= 1 or len(batches) == 1:
            results = [fn(batch) for batch in batches]
        else:
            with ThreadPoolExecutor(max_workers=self.concurrency) as pool:
                results = list(pool.map(fn, batches))
        return [vector for batch in results for vector in batch]

    def _get_client(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(timeout=60.0)
        return self._client

    def _add_usage(self, data: dict) -> None:
        usage = data.get("usage") or {}
        tokens = usage.get("total_tokens") or usage.get("input_tokens") or 0
        with self._lock:
            self.total_tokens += int(tokens)

    # ------------------------------------------------------------------ stub
    def _stub(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            seed = int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:8], "big")
            rng = np.random.default_rng(seed)
            vec = rng.standard_normal(self.dim)
            norm = float(np.linalg.norm(vec)) or 1.0
            vectors.append((vec / norm).tolist())
        return vectors

    # ------------------------------------------------------- openai 兼容接口
    def _openai_batch(self, batch: list[str]) -> list[list[float]]:
        if not self.api_key:
            raise RuntimeError("EMBEDDING_API_KEY 为空（或 DASHSCOPE_API_KEY）")
        if not self.base_url:
            raise RuntimeError("EMBEDDING_BASE_URL 为空，需填平台接口地址，如 https://xxx/v1")

        url = f"{self.base_url}/embeddings"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload: dict = {"model": self.model, "input": batch}
        if self.dim:
            payload["dimensions"] = self.dim

        last_error: Exception | None = None
        for attempt in range(6):
            try:
                response = self._get_client().post(url, headers=headers, json=payload)
                if response.status_code in RETRY_STATUS:
                    raise httpx.HTTPStatusError(
                        f"retryable status {response.status_code}",
                        request=response.request,
                        response=response,
                    )
                if (
                    response.status_code == 400
                    and "dimensions" in payload
                    and "dimension" in response.text.lower()
                ):
                    payload.pop("dimensions", None)
                    continue
                response.raise_for_status()
                data = response.json()
                items = sorted(data["data"], key=lambda item: item.get("index", 0))
                self._add_usage(data)
                return [item["embedding"] for item in items]
            except (httpx.HTTPError, KeyError, RuntimeError) as exc:  # noqa: PERF203
                last_error = exc
                if attempt == 5:
                    break
                time.sleep(min(2**attempt, 20))

        raise RuntimeError(f"embedding batch failed after retries: {last_error}")

    # -------------------------------------------------------- dashscope 原生
    def _dashscope_batch(self, batch: list[str]) -> list[list[float]]:
        if not self.api_key:
            raise RuntimeError("DASHSCOPE_API_KEY 为空")

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "input": {"texts": batch},
            "parameters": {"dimension": self.dim, "text_type": "document"},
        }

        last_error: Exception | None = None
        for attempt in range(6):
            try:
                response = self._get_client().post(
                    DASHSCOPE_URL, headers=headers, json=payload
                )
                if response.status_code in RETRY_STATUS:
                    raise httpx.HTTPStatusError(
                        f"retryable status {response.status_code}",
                        request=response.request,
                        response=response,
                    )
                response.raise_for_status()
                data = response.json()
                if "output" not in data:
                    raise RuntimeError(
                        f"dashscope error: {data.get('code')} {data.get('message')}"
                    )
                self._add_usage(data)
                return [item["embedding"] for item in data["output"]["embeddings"]]
            except (httpx.HTTPError, RuntimeError) as exc:  # noqa: PERF203
                last_error = exc
                if attempt == 5:
                    break
                time.sleep(min(2**attempt, 20))

        raise RuntimeError(f"embedding batch failed after retries: {last_error}")


def get_embedder() -> Embedder:
    settings = get_settings()
    return Embedder(
        provider=settings.embedding_provider,
        model=settings.embedding_model,
        dim=settings.embedding_dim,
        api_key=settings.embedding_api_key or settings.dashscope_api_key,
        base_url=settings.embedding_base_url,
        batch_size=settings.embedding_batch_size,
        concurrency=settings.embedding_concurrency,
    )
