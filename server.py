#!/usr/bin/env python3
"""
华夏帝王谱 · 本地同源静态服务与 Jev / LLM 反向代理（纯标准库，零依赖）

用法：
  python3 server.py
  # 直连 TypeSafe 官方 Jev API：
  JEV_UPSTREAM=https://api.typesafe.ai/v1 TYPESAFE_API_KEY=ts-... python3 server.py
  # 或指向自定义兼容 /v1/systemone 的网关：
  JEV_UPSTREAM=http://localhost:8080/v1 JEV_API_KEY=your-key python3 server.py
"""
from __future__ import annotations

import argparse
import http.client
import json
import mimetypes
import os
import threading
import time
import urllib.parse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Tuple

ROOT = Path(__file__).resolve().parent
DEFAULT_UPSTREAM = os.environ.get("JEV_UPSTREAM", "https://api.typesafe.ai/v1").rstrip("/")
DEFAULT_API_KEY = (
    os.environ.get("JEV_API_KEY")
    or os.environ.get("TYPESAFE_API_KEY")
    or os.environ.get("OPENAI_API_KEY")
    or ""
)
DEFAULT_MODEL = os.environ.get("JEV_MODEL", "jev-latest")
HAS_CONFIGURED_KEY = bool(
    os.environ.get("JEV_API_KEY")
    or os.environ.get("TYPESAFE_API_KEY")
    or os.environ.get("OPENAI_API_KEY")
)


def normalize_base_url(url: str) -> str:
    u = (url or DEFAULT_UPSTREAM).strip().rstrip("/")
    return u


def build_target_url(upstream: str, endpoint: str) -> str:
    base = normalize_base_url(upstream)
    if base.endswith(endpoint):
        return base
    parsed = urllib.parse.urlparse(base)
    if parsed.path in ("", "/"):
        return f"{base}/v1{endpoint}"
    return f"{base}{endpoint}"


_CONN_LOCAL = threading.local()


def _get_conn(scheme: str, netloc: str, timeout: float) -> http.client.HTTPConnection:
    conns = getattr(_CONN_LOCAL, "conns", None)
    if conns is None:
        conns = {}
        _CONN_LOCAL.conns = conns
    key = (scheme, netloc)
    conn = conns.get(key)
    if conn is None:
        cls = http.client.HTTPSConnection if scheme == "https" else http.client.HTTPConnection
        conn = cls(netloc, timeout=timeout)
        conns[key] = conn
    else:
        conn.timeout = timeout
    return conn


def _drop_conn(scheme: str, netloc: str) -> None:
    conns = getattr(_CONN_LOCAL, "conns", None)
    if not conns:
        return
    conn = conns.pop((scheme, netloc), None)
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass


def forward_json(
    target_url: str,
    payload: dict[str, Any],
    api_key: str,
    timeout: float = 20.0,
) -> Tuple[int, dict[str, Any], float]:
    parsed = urllib.parse.urlparse(target_url)
    scheme = parsed.scheme or "http"
    netloc = parsed.netloc
    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"

    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "Connection": "keep-alive",
        "Content-Length": str(len(body)),
    }
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    t0 = time.perf_counter()
    last_err = None
    for attempt in range(2):
        conn = _get_conn(scheme, netloc, timeout)
        try:
            conn.request("POST", path, body=body, headers=headers)
            resp = conn.getresponse()
            raw = resp.read().decode("utf-8", errors="replace")
            elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
            try:
                data = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                data = {"raw": raw} if 200 <= resp.status < 300 else {"error": {"message": raw or str(resp.reason)}}
            return resp.status, data, elapsed_ms
        except (http.client.RemoteDisconnected, BrokenPipeError, ConnectionResetError) as e:
            last_err = e
            _drop_conn(scheme, netloc)
            if attempt == 0:
                continue
        except (http.client.HTTPException, OSError) as e:
            last_err = e
            _drop_conn(scheme, netloc)
            break
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
    return 502, {"error": {"message": f"Upstream unreachable: {last_err}"}}, elapsed_ms


class GameProxyHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def log_message(self, format: str, *args) -> None:
        # Keep logs compact & readable
        path = self.path.split("?")[0]
        if path.startswith("/assets/"):
            return
        super().log_message(format, *args)

    def _send_json(self, status: int, data: dict[str, Any]) -> None:
        encoded = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(encoded)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        return json.loads(raw) if raw.strip() else {}

    def end_headers(self) -> None:
        path = self.path.split("?")[0]
        if path in ("", "/") or path.endswith(".html"):
            self.send_header("Cache-Control", "no-cache, must-revalidate")
        super().end_headers()

    def do_GET(self) -> None:
        path = self.path.split("?")[0]
        if path == "/api/health":
            self._send_json(
                200,
                {
                    "ok": True,
                    "proxy": True,
                    "default_upstream": DEFAULT_UPSTREAM,
                    "default_model": DEFAULT_MODEL,
                    "has_env_key": HAS_CONFIGURED_KEY,
                },
            )
            return
        super().do_GET()

    def do_POST(self) -> None:
        path = self.path.split("?")[0]
        if path not in ("/api/jev", "/api/chat"):
            self._send_json(404, {"error": {"message": f"Unknown endpoint: {path}"}})
            return

        try:
            body = self._read_json()
        except Exception as e:
            self._send_json(400, {"error": {"message": f"Invalid JSON body: {e}"}})
            return

        # Support optional envelope: { upstream, apiKey, payload } or direct API body
        if "payload" in body and isinstance(body["payload"], dict):
            upstream = normalize_base_url(body.get("upstream") or DEFAULT_UPSTREAM)
            api_key = (body.get("apiKey") or "").strip() or DEFAULT_API_KEY
            timeout = float(body.get("timeout") or 18.0)
            payload = body["payload"]
        else:
            upstream = DEFAULT_UPSTREAM
            api_key = DEFAULT_API_KEY
            timeout = 18.0
            payload = body

        endpoint = "/systemone" if path == "/api/jev" else "/chat/completions"
        target = build_target_url(upstream, endpoint)

        status, data, latency_ms = forward_json(target, payload, api_key, timeout=timeout)
        self._send_json(
            status,
            {
                "ok": 200 <= status < 300,
                "status": status,
                "target": target,
                "latency_ms": latency_ms,
                "data": data,
            },
        )


def main() -> None:
    mimetypes.add_type("application/javascript", ".js")
    mimetypes.add_type("image/webp", ".webp")
    parser = argparse.ArgumentParser(description="华夏帝王谱本地静态与 Jev 同源代理服务")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--upstream", default=None)
    parser.add_argument("--api-key", default=None)
    parser.add_argument("--model", default=None)
    args = parser.parse_args()

    global DEFAULT_UPSTREAM, DEFAULT_API_KEY, DEFAULT_MODEL, HAS_CONFIGURED_KEY
    if args.upstream:
        DEFAULT_UPSTREAM = normalize_base_url(args.upstream)
    if args.api_key:
        DEFAULT_API_KEY = args.api_key
        HAS_CONFIGURED_KEY = True
    if args.model:
        DEFAULT_MODEL = args.model

    server = ThreadingHTTPServer((args.host, args.port), GameProxyHandler)
    print(f"华夏帝王谱 已启动: http://{args.host}:{args.port}")
    print(f"代理上游: {DEFAULT_UPSTREAM} | 默认模型: {DEFAULT_MODEL}")
    print("按 Ctrl+C 停止")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止服务。")


if __name__ == "__main__":
    main()
