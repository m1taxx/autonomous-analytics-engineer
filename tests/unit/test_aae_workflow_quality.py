"""Exercise the actual HTTP research/report contract with a scripted local LLM."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from aae.api import create_app
from aae.llm.models import LLMRequest, LLMResponse


class _ReportProvider:
    is_external = False
    provider_name = "ollama"
    model = "scripted-quality-test"

    def __init__(self):
        self.metric_id = None

    def generate(self, request: LLMRequest) -> LLMResponse:
        if request.task_type == "agent_research_step":
            context = request.payload["dashboard_context"]
            if not context["metrics"]:
                output = {"action": "call_tool", "tool": "profile", "params": {}}
            else:
                metric = next(
                    m for m in context["metrics"] if m["label"].lower() == "rows"
                )
                self.metric_id = metric["evidence_id"]
                output = {
                    "action": "finish", "evidence_sufficient": True,
                    "report_spec": {
                        "title": "Dataset overview",
                        "sections": [{
                            "kind": "findings", "heading": "Rows",
                            "evidence_ids": [self.metric_id],
                        }],
                    },
                }
            answer = json.dumps(output)
        else:
            answer = f"Dataset contains [[{self.metric_id}]] rows."
        return LLMResponse(text=answer, input_tokens=10, output_tokens=10)


def _done(text):
    for frame in text.split("\n\n"):
        if frame.startswith("event: done\n"):
            return json.loads(frame.split("data: ", 1)[1])
    raise AssertionError("Missing final SSE done event.")


@pytest.mark.parametrize("stream", [False, True])
def test_report_http_contract(stream):
    provider = _ReportProvider()
    client = TestClient(create_app(llm_provider_factory=lambda: provider))
    response = client.post(
        "/api/v1/agent/stream" if stream else "/api/v1/agent",
        files={"file": ("orders.csv", b"region,revenue\nnorth,10\nsouth,20\n",
                        "text/csv")},
        data={
            "message": "Create an analytical report.",
            "research_mode": "deep", "use_llm": "true",
        },
    )
    assert response.status_code == 200
    if stream:
        body = _done(response.text)
        assert "event: validation" in response.text
    else:
        body = response.json()
    reports = [
        version for art in body["artifacts"] if art["kind"] == "report"
        for version in art["versions"] if version.get("report")
    ]
    assert len(reports) == 1
    version = reports[0]
    report = version["report"]
    assert version["verified"] is False
    assert report["dataset_fingerprint"] == body["dataset_fingerprint"]
    assert version["execution_id"] == report["execution_id"]
    row = report["sections"][0]["evidence"][0]
    assert row["id"] == provider.metric_id
    assert row["display"] == "2"
    assert row["source_step_id"]
