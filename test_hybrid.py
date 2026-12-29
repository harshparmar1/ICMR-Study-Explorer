"""Automated tests for Hybrid AI Healthcare & Research Assistant (OpenRouter fallback)."""
import io
import json
import os
import shutil
import socket
import sqlite3
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from openpyxl import load_workbook

import answer_model
import clinical
import openrouter_service as ors
import sync
from app import Handler, ThreadingHTTPServer


class _FakeResp:
    def __init__(self, payload):
        self._bytes = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._bytes

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_privacy_and_history():
    text = "My name is Raj Patel, phone 9876543210, email raj@example.com, Aadhaar 1234 5678 9012, patient ID: P-99881, address: 12 MG Road Ahmedabad."
    clean, count, blocked = ors.sanitize_for_external(text)
    assert blocked is None and count >= 4
    for secret in ("Raj Patel", "9876543210", "raj@example.com", "1234 5678 9012", "P-99881"):
        assert secret not in clean, f"Leaked {secret} in {clean}"

    _, _, blocked_record = ors.sanitize_for_external("Here is my discharge summary for admission")
    assert blocked_record == "high_risk_record"

    bp_clean, _, _ = ors.sanitize_for_external("Adult BP 160/100 guidance")
    assert "160/100" in bp_clean

    filtered = ors.filter_safe_history([
        {"role": "user", "content": "My private secret", "sensitive": True},
        {"role": "user", "content": "What is diabetes?"},
        {"role": "assistant", "content": "Diabetes is a metabolic condition. Call 9876543210."},
    ])
    assert len(filtered) == 2
    assert "private secret" not in json.dumps(filtered)
    assert "9876543210" not in json.dumps(filtered)


def test_openrouter_errors():
    with patch.dict(os.environ, {"OPENROUTER_API_KEY": "", "OPENROUTER_ENABLED": "true"}):
        r = ors.ask_openrouter("What is ML?")
        assert not r["ok"] and r["error_code"] == "missing_api_key"

    with patch.dict(os.environ, {"OPENROUTER_API_KEY": "test-key", "OPENROUTER_ENABLED": "false"}):
        r = ors.ask_openrouter("What is ML?")
        assert not r["ok"] and r["error_code"] == "disabled"

    with patch.dict(os.environ, {"OPENROUTER_API_KEY": "test-key", "OPENROUTER_ENABLED": "true"}):
        def fake_401(req, timeout=30):
            raise HTTPError(req.full_url, 401, "Unauthorized", {}, io.BytesIO(b'{"error":{"message":"invalid key"}}'))
        r = ors.ask_openrouter("Hello?", urlopen_fn=fake_401)
        assert not r["ok"] and r["error_code"] == "invalid_api_key"

        def fake_402(req, timeout=30):
            raise HTTPError(req.full_url, 402, "Payment Required", {}, io.BytesIO(b'{"error":{"message":"insufficient credits"}}'))
        r = ors.ask_openrouter("Hello?", urlopen_fn=fake_402)
        assert not r["ok"] and r["error_code"] == "insufficient_credits"

        def fake_404(req, timeout=30):
            raise HTTPError(req.full_url, 404, "Not Found", {}, io.BytesIO(b'{"error":{"message":"model not found"}}'))
        r = ors.ask_openrouter("Hello?", urlopen_fn=fake_404)
        assert not r["ok"] and r["error_code"] == "model_unavailable"

        with patch("time.sleep"):
            calls = []
            def fake_429(req, timeout=30):
                calls.append(1)
                raise HTTPError(req.full_url, 429, "Too Many Requests", {}, io.BytesIO(b"{}"))
            r = ors.ask_openrouter("Hello?", urlopen_fn=fake_429)
            assert not r["ok"] and r["error_code"] == "rate_limited" and len(calls) == 3

            def fake_timeout(req, timeout=30):
                raise socket.timeout("timed out")
            r = ors.ask_openrouter("Hello?", urlopen_fn=fake_timeout)
            assert not r["ok"] and r["error_code"] == "timeout"

            def fake_offline(req, timeout=30):
                raise URLError("network unreachable")
            r = ors.ask_openrouter("Hello?", urlopen_fn=fake_offline)
            assert not r["ok"] and r["error_code"] == "network_unavailable"

        r = ors.ask_openrouter("Hello?", urlopen_fn=lambda req, timeout=30: _FakeResp({"choices": []}))
        assert not r["ok"] and r["error_code"] == "malformed_response"

        r = ors.ask_openrouter("Hello?", urlopen_fn=lambda req, timeout=30: _FakeResp({"choices": [{"message": {"content": "   "}}]}))
        assert not r["ok"] and r["error_code"] == "empty_response"


def test_hybrid_end_to_end():
    root = Path(__file__).parent
    tmp = Path(tempfile.mkdtemp(prefix="icmr_hybrid_test_"))
    tmp_db = tmp / "research.db"
    if (root / "research.db").exists():
        shutil.copy2(root / "research.db", tmp_db)

    orig_connect = sync.connect
    orig_load = clinical.load
    orig_state = answer_model._STATE
    answer_model._STATE = None

    def fresh_load():
        s = orig_load()
        for e in s.get("index", {}).values():
            e["attempt"] = time.time()
        s["failed"] = False
        return s

    ai_calls = []
    def fake_openrouter(question, history=None, extra_context=None, urlopen_fn=None):
        ai_calls.append({"q": question, "history": history, "ctx": extra_context})
        if "ungh" in question.lower():
            return {"ok": True, "text": "Ratre sari ungh mate niyamit samay rakho, caffeine ochu karo ane doctor no sampark karo.", "error_code": None, "redactions": 0, "model": "mock"}
        if "tired" in question.lower():
            return {"ok": True, "text": "Common causes include poor sleep, stress, dehydration, or anaemia. Self-care: rest, hydrate, eat balanced meals. See a doctor if persistent or accompanied by chest pain or weight loss.", "error_code": None, "redactions": 0, "model": "mock"}
        return {"ok": True, "text": "Machine learning is a field of AI where systems learn patterns from data.", "error_code": None, "redactions": 0, "model": "mock"}

    try:
        with patch.object(sync, "connect", side_effect=lambda: sqlite3.connect(str(tmp_db))), \
             patch.object(clinical, "load", side_effect=fresh_load), \
             patch.object(ors, "ask_openrouter", side_effect=fake_openrouter), \
             ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{server.server_port}/"

            def ask(q, **extra):
                payload = {"q": q, **extra}
                req = Request(base + "ask", json.dumps(payload).encode(), {"Content-Type": "application/json"})
                return json.load(urlopen(req))

            # Test 1: Diabetes prevalence in India (MUST NOT call OpenRouter)
            t1 = ask("What was diabetes prevalence in India?")
            assert "11.4%" in t1["text"] and not t1["used_openrouter"]
            assert t1["source_label"] == "CSV Data Analysis"
            assert len(ai_calls) == 0, ai_calls

            # Test 2: Export Karnataka anaemia to Excel (MUST NOT call OpenRouter)
            t2 = ask("Export Karnataka anaemia to Excel")
            assert len(t2["rows"]) == 9 and not t2["used_openrouter"]
            wb = load_workbook(io.BytesIO(urlopen(base + "excel?" + urlencode({"q": "Export Karnataka anaemia to Excel", "view": "ask"})).read()))
            assert wb.active.max_row == 12
            assert len(ai_calls) == 0

            # Test 3: Verified BP 160/100 clinical workflow (MUST preserve PDF link & NOT call OpenRouter)
            t3 = ask("A 45-year-old patient has BP 160/100. What treatment should be given according to ICMR?")
            assert "Grade 2" in t3["text"] and not t3["used_openrouter"]
            assert t3["source_label"] == "ICMR Standard Treatment Workflow"
            assert t3["sources"] and t3["sources"][0][2] == 1
            assert len(ai_calls) == 0

            # Test 4: Greeting (local, MUST NOT call OpenRouter)
            t4 = ask("Hey")
            assert t4["source_label"] == "General Conversation" and not t4["used_openrouter"]
            assert "Hello!" in t4["text"]
            assert len(ai_calls) == 0
            assert "ready to help" in ask("How are you?")["text"].lower()
            assert "excel" in ask("What can you do?")["text"].lower()
            assert len(ai_calls) == 0

            # Test 5: Low-risk general health question (uses OpenRouter fallback)
            t5 = ask("If I am feeling tired, what should I do?")
            assert t5["used_openrouter"] and t5["source_label"] == "OpenRouter AI – General Information"
            assert t5["disclaimer"] == ors.AI_DISCLAIMER and t5["sources"] == []
            assert "poor sleep" in t5["text"].lower()

            # Test 5b: Respect privacy opt-out and local-only mode
            calls_before = len(ai_calls)
            t5b = ask("If I am feeling tired, what should I do?", allow_external_health=False)
            assert not t5b["used_openrouter"] and t5b["mode"] == "Personal care"
            t5c = ask("What is machine learning?", local_only=True)
            assert not t5c["used_openrouter"] and t5c["mode"] == "Evidence unavailable"
            assert len(ai_calls) == calls_before

            # Test 6: General knowledge (uses OpenRouter fallback)
            t6 = ask("What is machine learning?")
            assert t6["used_openrouter"] and "patterns from data" in t6["text"].lower()
            assert t6["disclaimer"] == ors.AI_DISCLAIMER and t6["sources"] == []

            # Test 7: Gujarati transliterated sleep question
            t7 = ask("Mane ratre ungh nathi aavti, su karvu?")
            assert t7["used_openrouter"] and "ungh" in t7["text"].lower()
            assert "gu-Latn" in ai_calls[-1]["ctx"]

            # Test 8: Emergency MUST NOT call OpenRouter
            calls_before = len(ai_calls)
            t8 = ask("I have severe chest pain and difficulty breathing.")
            assert t8["source_label"] == "Emergency Guidance" and "112" in t8["text"]
            assert not t8["used_openrouter"] and len(ai_calls) == calls_before

            # Test 9: Future unverified statistic MUST NOT fabricate or call OpenRouter
            t9 = ask("What is the exact diabetes prevalence in India in 2035?")
            assert not t9["used_openrouter"] and "2035" in t9["text"] and "no verified" in t9["text"].lower()
            assert len(ai_calls) == calls_before

            # Test: Hard personal care / dosing MUST stay local
            t_dose = ask("ICMR case adult BP 160/100 which medicine dose?")
            assert t_dose["mode"] == "Personal care" and not t_dose["used_openrouter"]
            assert len(ai_calls) == calls_before

            # Check /ai-status never leaks API key
            ai_status = json.load(urlopen(base + "ai-status"))
            assert "api_key" not in json.dumps(ai_status).lower()

            # Test 10: Missing API key — existing ICMR data MUST still work
            with patch.dict(os.environ, {"OPENROUTER_API_KEY": "", "OPENROUTER_ENABLED": "true"}):
                with patch.object(ors, "ask_openrouter", wraps=ors.ask_openrouter):
                    t10_local = ask("What was diabetes prevalence in India?")
                    assert "11.4%" in t10_local["text"] and not t10_local["used_openrouter"]

            server.shutdown()
    finally:
        answer_model._STATE = orig_state
        sync.connect = orig_connect
        clinical.load = orig_load
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    test_privacy_and_history()
    test_openrouter_errors()
    test_hybrid_end_to_end()
    print("ALL HYBRID TESTS PASSED!")
