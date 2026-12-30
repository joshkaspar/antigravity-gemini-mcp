"""OAuth 2.1 + MCP end-to-end test (simulates what the Gemini app does).

Flow: discovery -> dynamic client registration -> authorize (PKCE) -> token ->
tools/list -> tools/call. Usage: server/.venv/bin/python ../scripts/mcp_oauth_test.py
"""
import base64
import hashlib
import json
import secrets
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent.parent / "server"
BASE = "http://127.0.0.1:18900"


def gw_secret():
    return json.loads((SERVER_DIR / "config.json").read_text())["auth_token"]


def req(url, method="GET", data=None, headers=None, allow_redirects=True):
    r = urllib.request.Request(url, data=data, method=method)
    for k, v in (headers or {}).items():
        r.add_header(k, v)
    if data is not None and "Content-Type" not in (headers or {}):
        r.add_header("Content-Type", "application/x-www-form-urlencoded")
    opener = urllib.request.build_opener()
    if not allow_redirects:
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None
        opener = urllib.request.build_opener(NoRedirect)
    try:
        with opener.open(r, timeout=30) as resp:
            body = resp.read().decode()
            return resp.status, resp.headers, body  # email.message: case-insensitive .get
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read().decode()


def main():
    ok = True

    def step(name, cond, detail=""):
        nonlocal ok
        ok = ok and bool(cond)
        print(f"[{'PASS' if cond else 'FAIL'}] {name} {detail}")

    # 1. Discovery
    st, _, body = req(f"{BASE}/.well-known/oauth-protected-resource")
    pr = json.loads(body)
    step("discovery:protected-resource", st == 200 and pr.get("resource", "").endswith("/mcp"), f"resource={pr.get('resource')}")
    st, _, body = req(f"{BASE}/.well-known/oauth-authorization-server")
    as_md = json.loads(body)
    step("discovery:authorization-server",
         st == 200 and "token_endpoint" in as_md and "registration_endpoint" in as_md,
         f"token={as_md.get('token_endpoint')}")

    # 2. Dynamic client registration (RFC 7591)
    st, _, body = req(f"{BASE}/oauth/register", "POST",
                      data=json.dumps({"client_name": "smoke-test", "redirect_uris": ["com.smoke:/cb"]}).encode(),
                      headers={"Content-Type": "application/json"})
    reg = json.loads(body)
    step("register", st == 201 and reg.get("client_id"), f"client_id={reg.get('client_id')}")
    client_id = reg.get("client_id", "")

    # 3. Authorize page renders
    auth_qs = urllib.parse.urlencode({
        "client_id": client_id,
        "redirect_uri": "com.smoke:/cb",
        "response_type": "code",
        "state": "xyz",
        "code_challenge": "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM",
        "code_challenge_method": "S256",
    })
    st, _, body = req(f"{BASE}/oauth/authorize?{auth_qs}")
    step("authorize:page", st == 200 and "password" in body.lower())

    # 4. Authorize POST with the gateway token -> code
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    form = urllib.parse.urlencode({
        "client_id": client_id,
        "redirect_uri": "com.smoke:/cb",
        "state": "xyz",
        "scope": "mcp:tools",
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "password": gw_secret(),
    }).encode()
    st, hdrs, body = req(f"{BASE}/oauth/authorize", "POST", data=form, allow_redirects=False)
    loc = hdrs.get("Location", "")
    code = urllib.parse.parse_qs(urllib.parse.urlparse(loc).query).get("code", [""])[0]
    step("authorize:code", st == 302 and bool(code), f"status={st} code={code[:8]}...")

    # 5. Token exchange
    st, _, body = req(f"{BASE}/oauth/token", "POST", data=urllib.parse.urlencode({
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": "com.smoke:/cb",
        "client_id": client_id,
        "code_verifier": verifier,
    }).encode())
    tok_resp = json.loads(body)
    access = tok_resp.get("access_token", "")
    step("token", st == 200 and bool(access), f"token_type={tok_resp.get('token_type')} expires_in={tok_resp.get('expires_in')}")
    if not access:
        print("aborting; no access token")
        return 1

    # 6. MCP tools/list
    st, _, body = req(f"{BASE}/mcp", "POST",
                      data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode(),
                      headers={"Authorization": f"Bearer {access}", "Accept": "application/json, text/event-stream"})
    tl = json.loads(body)
    tools = tl.get("result", {}).get("tools", [])
    step("mcp:tools/list", st == 200 and len(tools) == 11, f"tools={len(tools)}")

    # 7. MCP tools/call check_server_health
    st, _, body = req(f"{BASE}/mcp", "POST",
                      data=json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                       "params": {"name": "check_server_health", "arguments": {"detail": False}}}).encode(),
                      headers={"Authorization": f"Bearer {access}", "Accept": "application/json, text/event-stream"})
    tc = json.loads(body)
    txt = tc.get("result", {}).get("content", [{}])[0].get("text", "")
    step("mcp:tools/call:health", st == 200 and not tc.get("result", {}).get("isError") and "ok" in txt,
         f"snippet={txt[:100]}")

    # 8. Raw gateway token works as Bearer (test-client compatibility path)
    st, _, body = req(f"{BASE}/mcp", "POST",
                      data=json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/list"}).encode(),
                      headers={"Authorization": f"Bearer {gw_secret()}", "Accept": "application/json, text/event-stream"})
    step("mcp:raw-token-bearer", st == 200 and "result" in json.loads(body))

    # 9. Unauthenticated request rejected with WWW-Authenticate
    st, hdrs, _ = req(f"{BASE}/mcp", "POST",
                      data=json.dumps({"jsonrpc": "2.0", "id": 4, "method": "tools/list"}).encode(),
                      headers={"Accept": "application/json, text/event-stream"}, allow_redirects=False)
    step("mcp:auth-required", st == 401 and "WWW-Authenticate" in hdrs, f"status={st}")

    print("\nALL PASS" if ok else "\nSOME FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())