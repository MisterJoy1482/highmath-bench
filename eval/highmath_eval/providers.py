"""模型调用层：OpenAI 兼容接口 + 离线 Mock。

为什么只做 OpenAI 兼容：DeepSeek / 通义千问（DashScope 兼容模式）/ 智谱 GLM /
Moonshot Kimi / 本地 vLLM / Ollama，全都提供 /v1/chat/completions。
换模型 = 换 config/models.json 里的一行，评测代码不动。

真跑 API 之前，Mock 能把这套流程（prompt → 回答 → 抽答案 → 打分 → 报表）
完整跑通，所以「拿到结果后的过程」现在就能验证。
"""

from __future__ import annotations

import hashlib
import json
import os
import ssl
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .extract import extract_choice


@dataclass
class ModelSpec:
    name: str
    provider: str = "openai_compatible"   # openai_compatible | mock
    model: str = ""
    base_url: str = ""
    api_key_env: str = ""
    temperature: float = 0.0
    max_tokens: int = 512
    timeout: int = 60
    retries: int = 3
    extra: Dict[str, Any] = field(default_factory=dict)
    # mock 专用
    skill: float = 0.8

    @staticmethod
    def from_dict(d: Dict[str, Any]) -> "ModelSpec":
        known = {k: v for k, v in d.items() if k in ModelSpec.__dataclass_fields__ and k != "extra"}
        extra = d.get("extra") or {}
        return ModelSpec(**known, extra=extra)


class ProviderError(RuntimeError):
    pass


def _ssl_context() -> Optional[ssl.SSLContext]:
    """Python 自带的证书列表在 macOS 上常常是空的，导致 CERTIFICATE_VERIFY_FAILED。

    依次尝试：环境变量指定的 CA → certifi → 系统证书（macOS /etc/ssl、Debian ca-certificates）。
    """
    cands = [os.environ.get("SSL_CERT_FILE"), "/etc/ssl/cert.pem",
             "/opt/homebrew/etc/ca-certificates/cert.pem",
             "/usr/local/etc/ca-certificates/cert.pem",
             "/etc/ssl/certs/ca-certificates.crt"]
    try:
        import certifi  # type: ignore

        cands.insert(1, certifi.where())
    except Exception:
        pass
    for path in cands:
        if path and os.path.exists(path):
            try:
                return ssl.create_default_context(cafile=path)
            except ssl.SSLError:
                continue
    return ssl.create_default_context()


class BaseProvider:
    def complete(self, messages: List[Dict[str, str]], record: Optional[Dict[str, Any]] = None) -> tuple[str, Dict[str, Any]]:
        """record 只给 Mock 用（真模型当然不需要知道答案），保持接口一致。"""
        raise NotImplementedError


class OpenAICompatibleProvider(BaseProvider):
    def __init__(self, spec: ModelSpec):
        self.spec = spec
        key = os.environ.get(spec.api_key_env, "") if spec.api_key_env else ""
        if spec.api_key_env and not key:
            raise ProviderError(f"缺少环境变量 {spec.api_key_env}（模型 {spec.name}）")
        self.api_key = key

    def complete(self, messages: List[Dict[str, str]], record: Optional[Dict[str, Any]] = None) -> tuple[str, Dict[str, Any]]:
        url = self.spec.base_url.rstrip("/") + "/chat/completions"
        payload: Dict[str, Any] = {
            "model": self.spec.model,
            "messages": messages,
            "temperature": self.spec.temperature,
            "max_tokens": self.spec.max_tokens,
            "stream": False,
        }
        payload.update(self.spec.extra)
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        last_err: Optional[Exception] = None
        for attempt in range(1, self.spec.retries + 1):
            t0 = time.time()
            try:
                req = urllib.request.Request(url, data=body, headers=headers, method="POST")
                if not hasattr(self, "_ctx"):
                    self._ctx = _ssl_context()
                with urllib.request.urlopen(req, timeout=self.spec.timeout, context=self._ctx) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                msg = data["choices"][0].get("message") or {}
                text = msg.get("content") or ""
                if not text.strip():
                    # 推理型模型（kimi-k3.1-pro 等）把思考放 reasoning_content，
                    # max_tokens 被思维链吃光时 content 就是空的，退回用思考内容兜底
                    text = msg.get("reasoning_content") or ""
                usage = data.get("usage") or {}
                return text, {
                    "latency_ms": int((time.time() - t0) * 1000),
                    "usage": {
                        "prompt_tokens": usage.get("prompt_tokens"),
                        "completion_tokens": usage.get("completion_tokens"),
                    },
                    "finish_reason": data["choices"][0].get("finish_reason"),
                }
            except (urllib.error.URLError, KeyError, json.JSONDecodeError, TimeoutError) as exc:
                last_err = exc
                time.sleep(min(2 ** attempt * 0.5, 8))
        raise ProviderError(f"{self.spec.name} 调用失败：{last_err}")


class MockProvider(BaseProvider):
    """确定性假模型：同一题永远给同一个回答，方便复现和演示流程。

    skill 决定答对概率，难度/板块再微调，让分层报表看起来像真数据。
    """

    DIFF_BONUS = {"基础": 0.10, "中档": 0.0, "压轴": -0.12}
    BOARD_BONUS = {"函数": 0.02, "数列": 0.0, "概率与统计": -0.02,
                   "立体几何": -0.05, "解析几何": -0.04, "导数及其应用": -0.06}

    def __init__(self, spec: ModelSpec):
        self.spec = spec

    def _hash(self, rec: Dict[str, Any], salt: str = "") -> int:
        key = f"{self.spec.name}:{salt}:{rec['id']}"
        return int(hashlib.md5(key.encode()).hexdigest()[:8], 16) % 1000 / 1000

    def complete(self, messages: List[Dict[str, str]], record: Optional[Dict[str, Any]] = None) -> tuple[str, Dict[str, Any]]:
        rec = record or {}
        gold = rec.get("answer", "A")
        seed = self._hash(rec)
        acc = self.spec.skill + self.DIFF_BONUS.get(rec.get("difficulty"), 0) \
            + self.BOARD_BONUS.get(rec.get("board"), 0)
        acc = max(0.05, min(0.98, acc))
        correct = seed < acc
        if correct:
            pred = gold
        else:
            others = [c for c in "ABCD" if c != gold]
            pred = others[int(seed * 1000) % len(others)]
        style = int(self._hash(rec, "style") * 100)
        text = self._style(style, pred, rec)
        return text, {"latency_ms": 0, "usage": {"prompt_tokens": None, "completion_tokens": None},
                      "finish_reason": "stop", "_pred_injected": pred}

    def complete_package(self, items: List[Dict[str, Any]]) -> tuple[str, Dict[str, Any]]:
        """包内逐题出答案，按「序号.字母」拼成一段——模拟真模型被批量要求后的输出。"""
        lines = []
        for i, rec in enumerate(items, 1):
            text, meta = self.complete([], record=rec)
            pred = meta.get("_pred_injected") or "A"
            # 故意留 1/40 的缺行，检验「包内缺答」能被标记出来
            if int(self._hash(rec, "drop") * 1000) % 40 == 0:
                continue
            lines.append(f"{i}.{pred}")
        return "\n".join(lines), {"latency_ms": 0,
                                 "usage": {"prompt_tokens": None, "completion_tokens": None}}

    def _style(self, style: int, pred: str, rec: Dict[str, Any]) -> str:
        if style < 52:
            return f"解析：\n先判断题干条件，再逐项代入验证。\n综合可得应选 {pred}。\n答案：{pred}"
        if style < 72:
            return f"故选{pred}。"
        if style < 84:
            return f"答案是 {pred}。"
        if style < 82:
            return pred
        if style < 90:
            return f"设所求为 x，由题意列式化简，最后比较四个选项，正确选项为 {pred}。"
        if style < 93:
            return f"根据题意，符合条件的选项是 {pred}。"
        if style < 96:
            return "这道题的图形没有给出，信息不足，无法确定答案。"
        return f"答案：{pred}（过程略）"


def build_provider(spec: ModelSpec) -> BaseProvider:
    if spec.provider == "mock":
        return MockProvider(spec)
    if spec.provider == "openai_compatible":
        return OpenAICompatibleProvider(spec)
    raise ProviderError(f"未知 provider：{spec.provider}")


def load_specs(path: str) -> Dict[str, ModelSpec]:
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    models = data.get("models", data)
    specs = {}
    for name, d in models.items():
        d = dict(d)
        d.setdefault("name", name)
        specs[name] = ModelSpec.from_dict(d)
    return specs
