from __future__ import annotations

import json
import shutil
import threading
from dataclasses import replace
from pathlib import Path

import pytest

import hyperparams
from hyperparams import PipelineConfig
from main import build_graph, pair_graph
from pipeline import app
from pipeline.cache import Cache
from pipeline.graph import pair_in
from pipeline.llm import RateLimiter
from pipeline.nodes.parse import parse_pdf
from pipeline.runtime import Runtime


def unlimited(cfg: PipelineConfig) -> PipelineConfig:
    """cfg without the LLM rate limit: the mocked API answers instantly."""
    return replace(cfg, run=replace(cfg.run, llm_requests_per_minute={}, llm_default_requests_per_minute=0))


def get_config() -> PipelineConfig:
    """The configuration in hyperparams.py for tests (local PyMuPDF parsing, as the
    defaults), without the LLM rate limit. LLM calls go to the mocked Groq API (``mock_llm``)."""
    return unlimited(hyperparams.PipelineConfig())


def run_pipeline(cfg: PipelineConfig, **kwargs) -> dict:
    return app.run(build_graph, cfg, **kwargs)


def run_one(folder: Path, cfg: PipelineConfig, tmp_path: Path) -> dict:
    """Run the per-pair graph on one pair's folder and return its handoff payload."""
    graph = pair_graph(cfg)
    rt = Runtime(cache=Cache(tmp_path / ".cache"), limiter=RateLimiter(0))
    run_dir = tmp_path / ".run" / "r"
    graph.invoke({**pair_in(folder), "run_dir": str(run_dir)}, config={"configurable": {"runtime": rt}})
    return json.loads((run_dir / folder.parent.name / folder.name / "handoff.json").read_text())


def pdf_text(pdf: bytes) -> str:
    return parse_pdf(pdf, hyperparams.ParseParams()).result["text"].strip()


class GroqAPIMock:
    """Mock for Groq's chat completions API (replaces ``pipeline.llm.groq_post``): finds which
    sample pair is in the prompt and answers with its truth (the answer file plus every
    change), like a right model would. ``calls`` holds each request; set ``reply`` to answer
    something else."""

    def __init__(self):
        from dummy_data.renewals import renewal_specs

        self.calls: list[dict] = []
        self.reply: dict | None = None
        self._lock = threading.Lock()
        self.pairs = [(pdf_text(s.old_pdf()), pdf_text(s.new_pdf()), {**s.expected, "changes": s.changes,
                                                                     "unclear": []}) for s in renewal_specs()]

    @property
    def models_used(self) -> set[str]:
        return {c["model"] for c in self.calls}

    def post(self, url, body, api_key, timeout):
        assert url.endswith("/openai/v1/chat/completions") and api_key == "test-key"
        prompt = body["messages"][-1]["content"]
        with self._lock:
            self.calls.append(body)
        answer = self.reply or next((a for old, new, a in self.pairs if old in prompt and new in prompt), None)
        if answer is None:
            raise AssertionError("Groq mock: the prompt contains none of the sample pairs")
        reply = {"choices": [{"message": {"role": "assistant", "content": json.dumps(answer)}, "finish_reason": "stop"}],
                 "usage": {"prompt_tokens": 2500, "completion_tokens": 300}}
        return 200, {}, json.dumps(reply).encode()


@pytest.fixture
def mock_llm(monkeypatch):
    api = GroqAPIMock()
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setattr("pipeline.llm.groq_post", api.post)
    return api


@pytest.fixture(autouse=True)
def no_api_keys(monkeypatch):
    """Tests never reach LlamaCloud, Claude, Gemini or Groq: without keys the real clients refuse to start."""
    for name in ("LLAMA_CLOUD_API_KEY", "ANTHROPIC_API_KEY", "LLAMA_CLOUD_BASE_URL",
                 "GEMINI_API_KEY", "GOOGLE_API_KEY", "GROQ_API_KEY"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]  # the project root (backend/tests/conftest.py)


@pytest.fixture(scope="session")
def sample_data(tmp_path_factory) -> Path:
    """The sample renewal pairs, generated once per test session (.data/ is not in git)."""
    from dummy_data import make_all

    data = tmp_path_factory.mktemp("sample_data")
    make_all(data)
    return data


@pytest.fixture
def workdir(tmp_path, sample_data):
    data = tmp_path / ".data"
    shutil.copytree(sample_data, data)
    return {"data": data, "runs": tmp_path / ".run", "cache": tmp_path / ".cache", "root": tmp_path}
