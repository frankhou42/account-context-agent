"""One call of a local model through Ollama."""

import json
import os
from dataclasses import dataclass, field

import httpx


class ModelError(Exception):
    pass


@dataclass
class Ollama:
    name: str = os.environ.get("ACCOUNTS_MODEL", "gemma3:4b")
    embedder: str = os.environ.get("ACCOUNTS_EMBEDDER", "nomic-embed-text")
    url: str = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
    timeout: float = 180
    calls: list[dict] = field(default_factory=list)

    def ask(self, system: str, user: str, schema: dict, limit: int = 900) -> dict:
        body = {"model": self.name, "stream": False, "format": schema,
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": user}],
                "options": {"temperature": 0, "seed": 1, "num_ctx": 8192,
                            "num_predict": limit}}  # fmt: skip
        try:
            r = httpx.post(f"{self.url}/api/chat", json=body, timeout=self.timeout)
            r.raise_for_status()
            answer = r.json()
            text = answer["message"]["content"]
        except (httpx.HTTPError, KeyError, ValueError) as e:
            raise ModelError(f"the model call failed ({type(e).__name__})") from e
        self.calls.append({"output": text, "tokens_in": answer.get("prompt_eval_count", 0),
                           "tokens_out": answer.get("eval_count", 0)})  # fmt: skip
        try:
            out = json.loads(text)
        except ValueError as e:
            raise ModelError("the model's answer is not JSON") from e
        if not isinstance(out, dict):
            raise ModelError("the model's answer is not an object")
        return out

    def embed(self, texts: list[str], kind: str) -> list[list[float]]:
        """One vector of length 1 for each text. `kind` is "query" or "document"."""
        body = {"model": self.embedder, "input": [f"search_{kind}: {t}" for t in texts]}
        try:
            r = httpx.post(f"{self.url}/api/embed", json=body, timeout=self.timeout)
            r.raise_for_status()
            out = r.json()["embeddings"]
            if len(out) != len(texts):
                raise ValueError("wrong number of vectors")
        except (httpx.HTTPError, KeyError, ValueError) as e:
            raise ModelError(f"the embedding model failed ({type(e).__name__})") from e
        return out
