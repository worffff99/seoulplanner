"""選用的輔助服務：把 naver.me / maps.app.goo.gl 短連結展開成完整網址。

網站本身完全靜態、不需要這個服務：貼完整連結或直接打地名都能用。
只有在你想「直接貼 App 分享出來的短連結」時，才需要部署它。

部署（例如 Render Web Service）：
  Build: pip install -r requirements.txt
  Start: gunicorn --timeout 40 --bind 0.0.0.0:$PORT app:app
  環境變數 PAGES_ORIGIN=https://<你的帳號>.github.io
"""

import os
import time
from collections import deque
from threading import Lock
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from flask import Flask, jsonify, request

SHORTENERS = {"naver.me", "maps.app.goo.gl", "goo.gl"}
TARGETS = SHORTENERS | {
    "map.naver.com", "m.map.naver.com", "place.naver.com", "m.place.naver.com",
    "www.google.com", "google.com", "maps.google.com", "www.google.co.kr",
}
UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
      "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")

app = Flask(__name__)
origin = os.environ.get("PAGES_ORIGIN", "").rstrip("/")
recent, lock = deque(), Lock()


def expand(url: str) -> str:
    """跟隨短連結跳轉，回傳最終網址；跳不過去就回空字串。"""
    for _ in range(5):
        req = Request(url, headers={"User-Agent": UA, "Accept-Language": "ko,en"})
        try:
            with urlopen(req, timeout=8) as resp:
                final = resp.geturl()
        except HTTPError as exc:            # urllib 會自己跟 3xx，這裡是真錯誤
            final = exc.geturl() or ""
        except (URLError, OSError) as exc:
            raise OSError(str(exc)) from exc
        if not final:
            return ""
        host = urlsplit(final).hostname or ""
        if host in SHORTENERS:
            if final != url:                  # 短連結再指向短連結，繼續跟
                url = final
                continue
            return ""                         # 跟不過去，等於沒有展開
        return final
    return ""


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

    u = (request.args.get("u") or "").strip()
    if not u or len(u) > 500 or not u.startswith("https://"):
        return jsonify(error="請提供有效的 https 短連結。"), 400

    host = urlsplit(u).hostname or ""
    if host not in SHORTENERS:
        # 只做短連結展開，避免變成任人使用的代理。
        return jsonify(error="只接受 naver.me、maps.app.goo.gl、goo.gl。"), 400

    now = time.monotonic()
    with lock:
        while recent and now - recent[0] >= 60:
            recent.popleft()
        if len(recent) >= 20:
            return jsonify(error="查詢過於頻繁，請一分鐘後再試。"), 429
        recent.append(now)

    try:
        final = expand(u)
    except OSError:
        return jsonify(error="暫時無法讀取這個短連結。"), 502

    if not final:
        return jsonify(error="無法展開這個短連結。"), 422
    host = urlsplit(final).hostname or ""
    if host not in TARGETS or host in SHORTENERS:
        return jsonify(error="短連結指向不支援的網站，或沒有展開。"), 422
    return jsonify(url=final)
