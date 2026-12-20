"""Unit and API tests for the conversational AI Analyst chat service."""

import json

from fastapi.testclient import TestClient

from aae.analytics import table_from_mappings
from aae.api.app import create_app
from aae.chat import normalize_history, run_chat_turn, select_chat_tools
from aae.llm import DisabledProvider


def _sample_rows() -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for i in range(40):
        rows.append(
            {
                "group": "control" if i < 20 else "treatment",
                "converted": 1
                if (i < 20 and i % 4 == 0) or (i >= 20 and i % 2 == 0)
                else 0,
                "revenue": 500.0 if i == 39 else 10.0 + (i % 5),
                "d1": 1 if i % 2 == 0 else 0,
                "d7": 1 if i % 4 == 0 else 0,
            }
        )
    return rows


def test_select_chat_tools_carries_followup_context() -> None:
    history = normalize_history(
        [
            {"role": "user", "content": "Покажи результаты A/B эксперимента"},
            {"role": "assistant", "content": "A/B ready."},
        ]
    )
    tools = select_chat_tools(
        "А является ли эта разница статистически значимой?", history
    )
    assert "ab" in tools


def test_normalize_history_redacts_pii_and_paths() -> None:
    history = normalize_history(
        [
            {
                "role": "user",
                "content": (
                    "Check alice@example.com or +380501234567 in /tmp/secret.csv"
                ),
            }
        ]
    )
    assert len(history) == 1
    assert "alice@example.com" not in history[0].content
    assert "[redacted-email]" in history[0].content
    assert "[redacted-phone]" in history[0].content
    assert "/tmp/secret.csv" not in history[0].content


def test_run_chat_turn_returns_verified_ab_and_retention_numbers() -> None:
    table = table_from_mappings(_sample_rows(), source_name="players.csv")
    result = run_chat_turn(
        table,
        message="Какой retention и результаты A/B теста?",
        use_llm=True,
        llm_provider_factory=DisabledProvider,
    )
    assert result["used_fallback"] is True
    assert "players.csv" in result["reply"]
    assert "A/B-эксперимент" in result["reply"]
    assert "Retention" in result["reply"]
    assert result["tools"]


def test_api_chat_and_stream_endpoints() -> None:
    app = create_app(llm_provider_factory=DisabledProvider)
    client = TestClient(app)
    csv_body = "group,converted,revenue,d1,d7\n" + "\n".join(
        f"{r['group']},{r['converted']},{r['revenue']},{r['d1']},{r['d7']}"
        for r in _sample_rows()
    )

    resp = client.post(
        "/api/v1/chat",
        files={"file": ("players.csv", csv_body.encode("utf-8"), "text/csv")},
        data={
            "message": "Evaluate A/B significance",
            "history_json": json.dumps([{"role": "user", "content": "hi"}]),
            "use_llm": "true",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["rows"] == 40
    assert body["used_fallback"] is True
    assert any(t["tool"] == "ab" for t in body["tools"])

    stream_resp = client.post(
        "/api/v1/chat/stream",
        files={"file": ("players.csv", csv_body.encode("utf-8"), "text/csv")},
        data={"message": "Check anomalies", "use_llm": "true"},
    )
    assert stream_resp.status_code == 200
    assert "text/event-stream" in stream_resp.headers["content-type"]
    text = stream_resp.text
    assert "event: tool" in text
    assert "event: token" in text
    assert "event: done" in text
