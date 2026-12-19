#!/usr/bin/env python3
"""
Job Scout: finds new job listings, has an LLM rank each one against *your* profile,
and learns from your thumbs-up / thumbs-down feedback over time.

Extracted from EDITH, my personal AI assistant. Standard library only, no pip installs.

  python3 job_scout.py scan            # search Adzuna, score new listings, print the ranked list
  python3 job_scout.py rate <id> up|down ["why"]   # teach it your taste
  python3 job_scout.py serve           # tracker at http://127.0.0.1:8890/tracker.html (React version: /react)

Configuration lives in files that are git-ignored (see config.example.json and profile.example.md).
"""
import hashlib
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(ROOT, "config.json")
PROFILE_FILE = os.path.join(ROOT, "profile.md")
JOBS_FILE = os.path.join(ROOT, "data", "jobs.json")
TRACKER_FILE = os.path.join(ROOT, "data", "tracker.json")

TRACKER_FIELDS = ("company", "role", "applied", "status", "next", "next_date", "link", "notes", "source")
TRACKER_STATUSES = ("Applied", "Assessment", "Interview", "Offer", "Hired", "Rejected", "No reply", "Withdrawn")
MIN_FIT = 5          # listings scored below this are hidden: the model is told to be strict
GEMINI_MODELS = ("gemini-3.1-flash-lite", "gemini-3.5-flash-lite")


# ---------- small JSON storage helpers ----------
def load_json(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, path)      # atomic: a crash never leaves a half-written file


def config():
    c = load_json(CONFIG_FILE, None)
    if c is None:
        sys.exit("No config.json yet: copy config.example.json to config.json and add your keys.")
    return c


def profile():
    try:
        return open(PROFILE_FILE).read().strip()
    except OSError:
        sys.exit("No profile.md yet: copy profile.example.md to profile.md and describe yourself.")


def job_id(j):
    """Stable short id, so the same listing seen twice is only scored once."""
    key = (j.get("title", "") + "|" + j.get("company", "")).lower()
    return hashlib.md5(key.encode()).hexdigest()[:12]


# ---------- 1. find listings (Adzuna's free jobs API) ----------
def adzuna_search(cfg, days=3):
    a = cfg["adzuna"]
    nope = re.compile(cfg.get("exclude_title_regex", r"$^"), re.I)   # cheap pre-filter before paying for LLM calls
    q = {"app_id": a["app_id"], "app_key": a["app_key"], "results_per_page": 50,
         "what_or": " ".join(cfg.get("search_words", [])), "where": cfg.get("where", ""),
         "distance": cfg.get("distance_km", 40), "max_days_old": days, "sort_by": "date",
         "content-type": "application/json"}
    url = f"https://api.adzuna.com/v1/api/jobs/{cfg.get('country', 'au')}/search/1?" + urllib.parse.urlencode(q)
    with urllib.request.urlopen(url, timeout=40) as r:
        results = json.load(r).get("results") or []
    out = []
    for j in results:
        title = re.sub(r"<[^>]+>", "", j.get("title", ""))
        if nope.search(title):
            continue
        pay = ""
        if j.get("salary_min"):
            lo, hi = j["salary_min"], j.get("salary_max") or j["salary_min"]
            pay = f"${lo:,.0f}" + (f"-${hi:,.0f}" if hi != lo else "")
        out.append({"title": title, "company": (j.get("company") or {}).get("display_name", ""),
                    "location": (j.get("location") or {}).get("display_name", ""), "pay": pay,
                    "link": j.get("redirect_url", ""), "desc": re.sub(r"<[^>]+>", "", j.get("description", ""))[:300]})
    return out


# ---------- 2. rank them with an LLM ----------
def gemini_json(prompt, key):
    """Ask Gemini for JSON. Tries each model in turn so one being unavailable doesn't stop the scan."""
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}],
                       "generationConfig": {"responseMimeType": "application/json", "temperature": 0}}).encode()
    for model in GEMINI_MODELS:
        try:
            req = urllib.request.Request(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                data=body, headers={"Content-Type": "application/json", "x-goog-api-key": key})
            with urllib.request.urlopen(req, timeout=90) as r:
                j = json.load(r)
            text = "".join(p.get("text", "") for p in j["candidates"][0]["content"]["parts"])
            start = min([i for i in (text.find("{"), text.find("[")) if i >= 0] or [0])
            return json.JSONDecoder().raw_decode(text[start:])[0]
        except Exception as e:      # network error, quota, malformed JSON: try the next model
            print(f"  {model}: {type(e).__name__}", file=sys.stderr)
    return None


def feedback_text(state):
    """Past thumbs-up/down with reasons, fed back into every prompt: this is how the scout learns your taste."""
    by_id = {j["id"]: j for j in state.get("recent", [])}
    lines = []
    for jid, r in sorted(state.get("ratings", {}).items(), key=lambda x: -x[1].get("at", 0))[:50]:
        j = by_id.get(jid)
        if not j:
            continue
        verdict = {"up": "WANTS roles like", "down": "does NOT want"}.get(r.get("vote"), "commented on")
        lines.append(f"- {verdict}: {j['title']} @ {j['company']} (you scored {j.get('fit')})"
                     + (f". Their note: {r['note']}" if r.get("note") else ""))
    return ("\n\nFEEDBACK ON PAST ROLES (follow it closely):\n" + "\n".join(lines)) if lines else ""


SCORING_RULES = """
Rate each job listing 1-10 for how good a fit it is for this person, using the profile above.
8-10 = one of their target role types that they could realistically get. 6-7 = a target type but a stretch,
or a strong stepping stone. 1-4 = needs skills or experience they have never had, or unrelated to their goals.
Never score high just because hours or pay suit them. Anything below 5 is hidden, so be strict and honest.
Reply as JSON: {"jobs": [{"i": 0, "fit": 7, "why": "one short sentence", "learn": "skill they'd need, or empty"}]}
"""


def score(jobs, state, key):
    lines = "\n".join(f"{i}. {j['title']} | {j['company']} | {j['location']} | {j['pay'] or 'pay not listed'} | {j['desc']}"
                      for i, j in enumerate(jobs))
    res = gemini_json(profile() + feedback_text(state) + "\n" + SCORING_RULES + "\nListings:\n" + lines, key) or {}
    for x in res.get("jobs", []):
        try:
            j = jobs[int(x["i"])]
            j["fit"] = max(1, min(10, int(x.get("fit", 0))))
            j["why"], j["learn"] = str(x.get("why", ""))[:200], str(x.get("learn", ""))[:120]
        except (KeyError, ValueError, IndexError, TypeError):
            continue
    return [j for j in jobs if j.get("fit", 0) >= MIN_FIT]


def scan(days=3):
    cfg = config()
    state = load_json(JOBS_FILE, {"seen": {}, "recent": [], "ratings": {}})
    found = adzuna_search(cfg, days)
    new = []
    for j in found:
        j["id"] = job_id(j)
        if j["id"] not in state["seen"]:
            state["seen"][j["id"]] = time.time()
            new.append(j)
    print(f"{len(found)} listings, {len(new)} new")
    kept = score(new, state, cfg["gemini_api_key"]) if new else []
    state["recent"] = sorted(kept + state.get("recent", []), key=lambda j: -j.get("fit", 0))[:150]
    save_json(JOBS_FILE, state)
    for j in sorted(kept, key=lambda j: -j["fit"]):
        print(f"[{j['fit']}/10] {j['title']} @ {j['company']}  ({j['id']})\n        {j['why']}"
              + (f"\n        to learn: {j['learn']}" if j.get("learn") else "") + f"\n        {j['link']}")
    return kept


def rate(jid, vote, note=None):
    state = load_json(JOBS_FILE, {})
    if jid not in {j["id"] for j in state.get("recent", [])} or vote not in ("up", "down"):
        return False
    state.setdefault("ratings", {})[jid] = {"vote": vote, "note": (note or "").strip()[:1500], "at": time.time()}
    save_json(JOBS_FILE, state)
    return True


# ---------- 3. application tracker (tiny JSON API + tracker.html) ----------
def tracker_save(body):
    """Add or update one application (id given = update). delete:true removes it."""
    st = load_json(TRACKER_FILE, {"apps": []})
    apps = st.setdefault("apps", [])
    tid = str(body.get("id") or "")[:24]
    if body.get("delete"):
        st["apps"] = [a for a in apps if a.get("id") != tid]
        save_json(TRACKER_FILE, st)
        return {"ok": True}
    item = next((a for a in apps if a.get("id") == tid), None) if tid else None
    if item is None:
        item = {"id": "t%x" % int(time.time() * 1000), "added": time.time()}
        apps.append(item)
    for k in TRACKER_FIELDS:
        if k in body:
            item[k] = str(body[k] or "").strip()[:3000 if k == "notes" else 300]
    if item.get("status") not in TRACKER_STATUSES:
        item["status"] = "Applied"
    if not item.get("company") and not item.get("role"):
        apps.remove(item)
        return {"ok": False, "error": "company or role needed"}
    item["updated"] = time.time()
    save_json(TRACKER_FILE, st)
    return {"ok": True, "item": item}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/tracker/list":
            st = load_json(TRACKER_FILE, {"apps": []})
            return self._send(200, {"apps": st.get("apps", []), "statuses": TRACKER_STATUSES})
        pages = {"/": "tracker.html", "/tracker.html": "tracker.html", "/react": "tracker-react.html"}
        if self.path in pages:
            with open(os.path.join(ROOT, pages[self.path]), "rb") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/tracker/save":
            return self._send(404, {"error": "not found"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0)) or 0) or b"{}")
        except ValueError:
            return self._send(400, {"error": "bad json"})
        self._send(200, tracker_save(body))

    def log_message(self, *a):
        pass


def main(argv):
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "scan":
        scan(int(argv[2]) if len(argv) > 2 else 3)
    elif cmd == "rate" and len(argv) >= 4:
        print("saved" if rate(argv[2], argv[3], " ".join(argv[4:])) else "unknown id or vote (use up/down)")
    elif cmd == "serve":
        port = 8890
        print(f"Tracker on http://127.0.0.1:{port}/tracker.html  (Ctrl+C to stop)")
        ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()   # localhost only
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv)
