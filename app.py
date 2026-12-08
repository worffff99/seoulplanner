import os
import time
from collections import deque
from threading import Lock
from flask import Flask, jsonify, request
from seoul_naver_autofill import resolve

app = Flask(__name__)
origin = os.environ.get("PAGES_ORIGIN", "").rstrip("/")
recent, lock = deque(), Lock()

@app.get("/health")
def health():
    return {"ok": True}

@app.after_request
def cors(response):
    if request.path == "/api/naver":
        response.vary.add("Origin")
        response.headers["Cache-Control"] = "no-store"
        if origin and request.headers.get("Origin") == origin:
            response.headers["Access-Control-Allow-Origin"] = origin
    return response

@app.get("/api/naver")
def naver():
    if not origin or request.headers.get("Origin") != origin:
        return jsonify(error="GitHub Pages origin is not configured or allowed."), 403
    u = request.args.get("u", "").strip()
    if not u or len(u) > 3500:
        return jsonify(error="請貼上有效的 Naver Map 地點分享連結。"), 400
    # Small per-process cap. Origin checking is not authentication.
    now = time.monotonic()
    with lock:
        while recent and now - recent[0] >= 60:
            recent.popleft()
        if len(recent) >= 20:
            return jsonify(error="查詢過於頻繁，請一分鐘後再試。"), 429
        recent.append(now)
    try:
        result = resolve(u)
        return jsonify({k:result[k] for k in ("name", "address", "category", "lat", "lng") if k in result})
    except ValueError as exc:
        return jsonify(error=str(exc)), 422
    except OSError:
        return jsonify(error="暫時無法從 Naver 讀取這個地點。"), 502
