"""End-to-end smoke test for the Linux port of antigravity-gemini-mcp gateway.

Usage: server/.venv/bin/python ../scripts/smoke_test.py
Reads the auth token from config.json; never prints it.
"""
import base64
import hashlib
import json
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent.parent / "server"
BASE = "http://127.0.0.1:18900"


def _gw_secret():
    return json.loads((SERVER_DIR / "config.json").read_text())["auth_token"]


def call(method: str, path: str, body=None, headers=None, timeout=60):
    url = BASE + path
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("X-Auth-Token", _gw_secret())
    req.add_header("Content-Type", "application/json")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode()
            return r.status, (json.loads(raw) if raw.strip().startswith(("{", "[")) else raw)
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, raw[:300]


def main():
    results = []

    def step(name, ok, detail=""):
        results.append((name, ok, detail))
        print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")

    # 1. ping
    st, body = call("GET", "/api/ping")
    step("ping", st == 200 and body.get("ok"), f"status={st} body={json.dumps(body)[:120]}")

    # 2. health (exercises hub discovery -> cli-server.json)
    st, body = call("GET", "/api/health")
    step("health", st == 200 and body.get("ok") is True,
         f"hubs={body.get('active_hub_count')} tasks={body.get('running_task_count')}")

    # 3. models (LS RPC GetCascadeModelConfigData)
    st, body = call("GET", "/api/models")
    models = body.get("models", [])
    step("models", st == 200 and len(models) > 0, f"count={len(models)} first={models[0]['name'] if models else '-'}")

    # 4. projects
    st, body = call("GET", "/api/projects")
    projs = body.get("projects", [])
    step("projects", st == 200, f"count={len(projs)}")

    # 5. conversations list
    st, body = call("GET", "/api/conversations")
    convs = body.get("conversations", [])
    step("list_conversations", st == 200, f"count={len(convs)}")

    # 6. dispatch a real task (fast tier, tiny prompt)
    st, body = call("POST", "/api/conversations", {
        "prompt": "Create a file called hello_port.txt containing exactly: port-ok. Then reply DONE.",
        "title": "linux-port-smoke",
        "model": "fast",
    }, timeout=90)
    cid = (body or {}).get("conversationId", "")
    step("create_task", st == 200 and bool(cid), f"status={st} cid={cid[:13]} err={str(body)[:150] if st != 200 else ''}")
    if not cid:
        return finish(results)

    # 7. poll for completion (up to 120s)
    final = None
    for i in range(24):
        time.sleep(5)
        st, body = call("GET", f"/api/conversations/{cid}/messages")
        if st != 200:
            continue
        msgs = body.get("messages", [])
        status = body.get("status", "")
        last_assistant = ""
        for m in msgs:
            if m.get("role") == "assistant" and m.get("content"):
                last_assistant = m["content"]
        if "DONE" in last_assistant.upper() or "IDLE" in status.upper():
            # IDLE can appear before first run; require DONE or a file check
            if "DONE" in last_assistant.upper():
                final = (status, last_assistant[-120:])
                break
    created = Path("/home/josh/Projects/hello_port.txt")
    # task cwd was ANTIGRAVITY_HOME/scratch since no project_path given
    scratch = Path.home() / ".gemini/antigravity-cli/scratch/hello_port.txt"
    file_ok = created.exists() or scratch.exists()
    step("task_completion", final is not None or file_ok,
         f"final={final} file={created.exists() or scratch.exists()}")

    # 8. stop (should be a no-op on idle conv but must not error)
    st, body = call("POST", f"/api/conversations/{cid}/stop")
    step("stop", st == 200 and body.get("ok"), f"status={body.get('status')}")

    # 9. file tools via /api/files
    st, body = call("GET", "/api/files?path=" + urllib.parse.quote(str(Path.home())))
    step("list_files", st == 200 and len(body.get("entries", [])) > 0, f"entries={len(body.get('entries', []))}")

    return finish(results)


def finish(results):
    failed = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(failed)}/{len(results)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())