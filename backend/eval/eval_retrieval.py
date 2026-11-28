"""
Minimal retrieval eval harness (Roadmap: eval suite).

Usage:
    python eval/eval_retrieval.py --base-url http://localhost:8000

Seeds 2 tiny docs via /upload?background=false, asks 3 fixed questions via
POST /query (non-streaming fallback: reads SSE and takes the done event),
and reports answer rate + citation presence + latency. Exits non-zero if
any question returns zero sources.
"""

import argparse
import json
import time
import urllib.request

SEED_DOCS = {
    "eval_cats.txt": "Cats are small domesticated mammals. Cats purr when happy and sleep 16 hours a day.",
    "eval_rag.txt": "Retrieval Augmented Generation grounds LLM answers in retrieved chunks with citations.",
}
QUESTIONS = [
    "How many hours a day do cats sleep?",
    "What does Retrieval Augmented Generation do?",
    "Do cats purr when happy?",
]


def _post(base, path, body=None, files=None):
    if files:
        import uuid as _uuid

        boundary = _uuid.uuid4().hex
        chunks = b""
        for name, content in files:
            chunks += (
                f"--{boundary}\r\nContent-Disposition: form-data; "
                f'name="files"; filename="{name}"\r\n\r\n'
            ).encode() + content + b"\r\n"
        chunks += f"--{boundary}--\r\n".encode()
        req = urllib.request.Request(
            base + path + "?background=false",
            data=chunks,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
    else:
        req = urllib.request.Request(
            base + path,
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "Accept": "text/event-stream"},
            method="POST",
        )
    with urllib.request.urlopen(req, timeout=300) as r:
        return r.read().decode()


def _ask(base, q):
    raw = _post(base, "/query", {"query": q, "top_k": 5})
    sources, answer = [], ""
    for line in raw.splitlines():
        if line.startswith("data:"):
            payload = line[5:].strip()
            if payload in ("[DONE]", ""):
                continue
            try:
                evt = json.loads(payload)
            except Exception:
                continue
            if evt.get("type") == "sources":
                sources = evt.get("sources", [])
            elif evt.get("type") == "chunk":
                answer += evt.get("content", "")
    return answer, sources


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://localhost:8000")
    args = ap.parse_args()
    print("Seeding docs ...")
    _post(args.base_url, "/upload", files=[(k, v.encode()) for k, v in SEED_DOCS.items()])
    passed, lat = 0, []
    for q in QUESTIONS:
        t0 = time.perf_counter()
        answer, sources = _ask(args.base_url, q)
        dt = (time.perf_counter() - t0) * 1000
        lat.append(dt)
        ok = bool(sources) and len(answer) > 10
        passed += ok
        print(f"[{'PASS' if ok else 'FAIL'}] {q!r} -> {len(sources)} sources, {len(answer)} chars, {dt:.0f}ms")
    print(f"\nEval: {passed}/{len(QUESTIONS)} passed, avg latency {sum(lat)/len(lat):.0f}ms")
    raise SystemExit(0 if passed == len(QUESTIONS) else 1)


if __name__ == "__main__":
    main()
