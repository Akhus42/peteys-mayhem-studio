"""YouTube door for Petey's Mayhem Studio (29 Nov 2026). Standard library only.

Safety first, always:
- Secrets: youtube_client_secret.json and youtube_token.json are read here and nowhere else. Nothing in this file
  ever prints, logs, returns or sends their contents anywhere except Google's own OAuth endpoints.
- Nothing is uploaded or posted by this file on its own. Uploads happen only through upload(), which the studio
  calls after its checks (the automatic privacy check, Petey's decision). Comment replies go through reply(), which the
  studio calls only after the channel owner's approval.
- Default privacy for uploads is "private".

The channel owner logs in once with LOGIN_YOUTUBE.bat (the app is in Google's Testing mode, so about once a week).
"""
import json
import os
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CLIENT = os.path.join(HERE, "youtube_client_secret.json")
TOKEN = os.path.join(HERE, "youtube_token.json")
SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.force-ssl"]
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/youtube/v3"


class NeedsLogin(Exception):
    """The weekly Google login ran out (or never happened). The owner runs LOGIN_YOUTUBE.bat."""


def _client():
    with open(CLIENT, encoding="utf-8") as f:
        c = json.load(f)
    c = c.get("installed") or c.get("web") or {}
    return c["client_id"], c["client_secret"]


def _post_form(url, data):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())


def status():
    """Safe to show anywhere: says whether we can talk to YouTube, never what the token is."""
    if not os.path.exists(CLIENT):
        return {"ready": False, "why": "no youtube_client_secret.json"}
    if not os.path.exists(TOKEN):
        return {"ready": False, "why": "not logged in yet"}
    try:
        _access_token()
        return {"ready": True}
    except NeedsLogin:
        return {"ready": False, "why": "login expired, run LOGIN_YOUTUBE.bat"}
    except Exception as e:
        return {"ready": False, "why": f"Google not reachable ({type(e).__name__})"}


def login():
    """One-time (weekly) login in the browser on the laptop. Run by LOGIN_YOUTUBE.bat."""
    import http.server
    import webbrowser
    cid, csec = _client()
    state = secrets.token_urlsafe(16)
    got = {}

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if q.get("state", [""])[0] == state and "code" in q:
                got["code"] = q["code"][0]
                msg = "Petey's Mayhem Studio is connected to YouTube. You can close this tab."
            else:
                got["error"] = q.get("error", ["no code"])[0]
                msg = "Login did not finish: " + got["error"]
            body = f"<html><body style='font:20px sans-serif;background:#05070b;color:#eee;padding:40px'>{msg}</body></html>".encode()
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    redirect = f"http://127.0.0.1:{srv.server_port}"
    url = AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": cid, "redirect_uri": redirect, "response_type": "code", "scope": " ".join(SCOPES),
        "access_type": "offline", "prompt": "consent", "state": state})
    print("Opening the Google login in your browser...")
    print("Pick the account, then the channel 'Petey's Mayhem Studio'.")
    webbrowser.open(url)
    srv.timeout = 300
    t0 = time.time()
    while not got and time.time() - t0 < 300:
        srv.handle_request()
    srv.server_close()
    if "code" not in got:
        print("Login not finished:", got.get("error", "timed out"))
        return False
    tok = _post_form(TOKEN_URL, {"code": got["code"], "client_id": cid, "client_secret": csec,
                                 "redirect_uri": redirect, "grant_type": "authorization_code"})
    if "refresh_token" not in tok:
        print("Google did not give a long-lived login. Try again.")
        return False
    tok["obtained"] = time.time()
    with open(TOKEN, "w", encoding="utf-8") as f:
        json.dump(tok, f)
    ch = channel()
    print("Connected to channel:", ch.get("title", "?") if ch else "?")
    return True


def _access_token():
    if not os.path.exists(TOKEN):
        raise NeedsLogin("not logged in")
    with open(TOKEN, encoding="utf-8") as f:
        tok = json.load(f)
    if tok.get("access_token") and time.time() < tok.get("obtained", 0) + tok.get("expires_in", 0) - 120:
        return tok["access_token"]
    cid, csec = _client()
    try:
        new = _post_form(TOKEN_URL, {"client_id": cid, "client_secret": csec,
                                     "refresh_token": tok["refresh_token"], "grant_type": "refresh_token"})
    except urllib.error.HTTPError as e:
        if e.code in (400, 401):
            raise NeedsLogin("login expired")
        raise
    tok.update(access_token=new["access_token"], expires_in=new.get("expires_in", 3600), obtained=time.time())
    with open(TOKEN, "w", encoding="utf-8") as f:
        json.dump(tok, f)
    return tok["access_token"]


def _api(method, path, params=None, body=None):
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Authorization": "Bearer " + _access_token(), "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode() or "{}")


def channel():
    """The logged-in channel: id and title (no secrets)."""
    items = _api("GET", "/channels", {"part": "snippet", "mine": "true"}).get("items", [])
    return {"id": items[0]["id"], "title": items[0]["snippet"]["title"]} if items else {}


def upload(path, title, description="", tags=None, privacy="private"):
    """Resumable upload. Call ONLY after the studio's checks. Returns the new video id."""
    meta = {"snippet": {"title": title[:100], "description": description[:4900], "tags": (tags or [])[:15],
                        "categoryId": "23"},                                   # 23 = Comedy
            "status": {"privacyStatus": privacy if privacy in ("private", "unlisted", "public") else "private",
                       "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}}
    size = os.path.getsize(path)
    req = urllib.request.Request(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        data=json.dumps(meta).encode(), method="POST",
        headers={"Authorization": "Bearer " + _access_token(), "Content-Type": "application/json; charset=UTF-8",
                 "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(size)})
    with urllib.request.urlopen(req, timeout=60) as r:
        session = r.headers["Location"]
    with open(path, "rb") as f:
        put = urllib.request.Request(session, data=f.read(), method="PUT",
                                     headers={"Content-Type": "video/mp4", "Content-Length": str(size)})
        with urllib.request.urlopen(put, timeout=1800) as r:
            return json.loads(r.read().decode())["id"]


def comments(video_id, n=50):
    """Newest top-level comments on one of Petey's videos (read only)."""
    out = []
    try:
        res = _api("GET", "/commentThreads", {"part": "snippet", "videoId": video_id, "maxResults": n, "order": "time"})
    except urllib.error.HTTPError:
        return out
    for it in res.get("items", []):
        c = it["snippet"]["topLevelComment"]
        s = c["snippet"]
        out.append({"id": c["id"], "author": s.get("authorDisplayName", ""), "text": s.get("textOriginal", ""),
                    "at": s.get("publishedAt", ""), "replies": it["snippet"].get("totalReplyCount", 0)})
    return out


def reply(comment_id, text):
    """Post a reply. Call ONLY after the channel owner's approval."""
    return _api("POST", "/comments", {"part": "snippet"},
                {"snippet": {"parentId": comment_id, "textOriginal": text[:9000]}}).get("id")


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "login":
        ok = login()
        print("Done." if ok else "Not connected.")
    else:
        print(status())
