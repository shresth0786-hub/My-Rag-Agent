"""
Roadmap unit tests — hermetic (no external services, no heavy deps).

Heavy third-party modules that are only installed inside Docker
(qdrant_client, fitz, paddle, ...) are stubbed in sys.modules before
any app.* import so these tests run on a bare checkout + CI light install.
Covers: cache key stability + memory fallback, JWT round-trip, RBAC ranks,
AppMetrics counters.
"""

import asyncio
import sys
from unittest.mock import MagicMock

_HEAVY = [
    "asyncpg",
    "google",
    "google.api_core",
    "google.api_core.exceptions",
    "google.generativeai",
    "markdown",
    "numpy",
    "qdrant_client",
    "qdrant_client.http",
    "qdrant_client.http.models",
    "qdrant_client.local",
    "fitz",
    "pymupdf",
    "paddle",
    "paddleocr",
    "cv2",
    "docx",
    "pptx",
    "openpyxl",
    "pandas",
    "PIL",
    "pytesseract",
    "langgraph",
    "langgraph.graph",
    "langchain_google_genai",
    "langchain_community",
]
for _name in _HEAVY:
    try:
        __import__(_name)
    except Exception:
        sys.modules[_name] = MagicMock()

from app.services import cache_service  # noqa: E402
from app.services.app_metrics import AppMetrics  # noqa: E402
from app.services.auth_service import (  # noqa: E402
    create_access_token,
    decode_token,
    hash_password,
    role_satisfies,
    verify_password,
)
from app.db.roadmap_models import UserRole  # noqa: E402


def test_cache_key_stable_and_scoped():
    k1 = cache_service.cache_key("Hello?", 5, None, None)
    k2 = cache_service.cache_key("  hello? ", 5, None, None)
    k3 = cache_service.cache_key("Hello?", 5, None, "a@x.com")
    assert k1 == k2
    assert k1 != k3


def test_memory_cache_roundtrip():
    async def _go():
        cache_service._mem_store.clear()
        from app.config import get_settings

        assert get_settings().QUERY_CACHE_ENABLED is True
        key = cache_service.cache_key("unit test q", 5, None, None)
        assert await cache_service.cache_get(key) is None
        await cache_service.cache_set(key, {"answer": "42", "sources": []})
        assert (await cache_service.cache_get(key))["answer"] == "42"

    asyncio.run(_go())


def test_password_hash_and_verify():
    h = hash_password("supersecret123")
    assert verify_password("supersecret123", h)
    assert not verify_password("wrong", h)


def test_jwt_roundtrip():
    tok = create_access_token("u@example.com", "admin")
    payload = decode_token(tok)
    assert payload and payload["sub"] == "u@example.com"
    assert decode_token("bogus") is None


def test_rbac_ranks():
    assert role_satisfies("admin", UserRole.USER)
    assert role_satisfies("user", UserRole.VIEWER)
    assert not role_satisfies("viewer", UserRole.USER)
    assert not role_satisfies("user", UserRole.ADMIN)


def test_app_metrics_snapshot():
    m = AppMetrics()
    m._init()  # reset singleton state for test isolation
    m.record_query(100.0, False)
    m.record_query(50.0, True)
    s = m.snapshot()
    assert s["queries_total"] == 2
    assert s["cache_hit_rate"] == 0.5
    assert "rag_queries_total" in m.prometheus()
