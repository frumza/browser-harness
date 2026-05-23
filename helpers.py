"""Browser control via CDP. Read, edit, extend -- this file is yours."""
import base64, json, os, socket, time, urllib.error, urllib.request
from pathlib import Path
from urllib.parse import urlparse


def _load_env():
    p = Path(__file__).parent / ".env"
    if not p.exists():
        return
    for line in p.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env()

NAME = os.environ.get("BU_NAME", "default")
SOCK = f"/tmp/bu-{NAME}.sock"
INTERNAL = ("chrome://", "chrome-untrusted://", "devtools://", "chrome-extension://", "about:")


def _send(req):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.connect(SOCK)
    s.sendall((json.dumps(req) + "\n").encode())
    data = b""
    while not data.endswith(b"\n"):
        chunk = s.recv(1 << 20)
        if not chunk: break
        data += chunk
    s.close()
    r = json.loads(data)
    if "error" in r: raise RuntimeError(r["error"])
    return r


def cdp(method, session_id=None, **params):
    """Raw CDP.

    CDP params are passed as KEYWORD arguments, NOT as a positional dict.

        ok  cdp('Page.navigate', url='https://example.com')
        ok  cdp('DOM.getDocument', depth=-1)
        ok  cdp('DOM.setFileInputFiles', files=[path], nodeId=nid, session_id=sid)
        BAD cdp('DOM.getDocument', {'depth': -1})            # binds dict to session_id, cryptic CDP error
        BAD cdp('DOM.getDocument', {'depth': -1}, session_id=sid)  # same trap

    The footgun: many CDP wrappers (Playwright, Puppeteer) accept a positional
    params dict. This one doesn't — and silently misroutes the dict to
    session_id, which then fails downstream with 'Message may have string
    sessionId property'. Guard below detects the mistake and raises a clear error.
    """
    if isinstance(session_id, dict):
        sample = ", ".join(f"{k}={v!r}" for k, v in list(session_id.items())[:3])
        raise TypeError(
            f"cdp({method!r}, ...): params must be keyword arguments, not a positional dict.\n"
            f"  You passed: cdp({method!r}, {session_id!r})\n"
            f"  Did you mean: cdp({method!r}, {sample})  "
            f"or  cdp({method!r}, **{session_id!r})?"
        )
    return _send({"method": method, "params": params, "session_id": session_id}).get("result", {})


def drain_events():  return _send({"meta": "drain_events"})["events"]


# --- navigation / page ---
def goto(url, session_id=None):
    r = cdp("Page.navigate", session_id=session_id, url=url)
    d = (Path(__file__).parent / "domain-skills" / (urlparse(url).hostname or "").removeprefix("www.").split(".")[0])
    return {**r, "domain_skills": sorted(p.name for p in d.rglob("*.md"))[:10]} if d.is_dir() else r

def page_info(session_id=None):
    """{url, title, w, h, sx, sy, pw, ph} — viewport + scroll + page size.

    If a native dialog (alert/confirm/prompt/beforeunload) is open, returns
    {dialog: {type, message, ...}} instead — the page's JS thread is frozen
    until the dialog is handled (see interaction-skills/dialogs.md)."""
    dialog = _send({"meta": "pending_dialog", "session_id": session_id}).get("dialog")
    if dialog:
        return {"dialog": dialog}
    r = cdp("Runtime.evaluate",
            session_id=session_id,
            expression="JSON.stringify({url:location.href,title:document.title,w:innerWidth,h:innerHeight,sx:scrollX,sy:scrollY,pw:document.documentElement.scrollWidth,ph:document.documentElement.scrollHeight})",
            returnByValue=True)
    return json.loads(r["result"]["value"])

# --- input ---
def click(x, y, button="left", clicks=1, session_id=None):
    cdp("Input.dispatchMouseEvent", session_id=session_id, type="mousePressed", x=x, y=y, button=button, clickCount=clicks)
    cdp("Input.dispatchMouseEvent", session_id=session_id, type="mouseReleased", x=x, y=y, button=button, clickCount=clicks)

def type_text(text, session_id=None):
    cdp("Input.insertText", session_id=session_id, text=text)


def material_click(x, y, button="left", session_id=None):
    """Click for Angular/Polymer/Material Design components that ignore zero-gap
    press+release as a phantom interaction (Google Ads, GA4, Workspace admin,
    older Firebase console).

    Difference from click(): a 50ms gap between mousePressed and mouseReleased.
    That gap is enough for Material's pointerdown handler to register the press
    as a real click before the release fires. Without it, material-checkbox,
    material-button, and some material-input elements just no-op.

    See interaction-skills/material-ui.md."""
    cdp("Input.dispatchMouseEvent", session_id=session_id, type="mousePressed", x=x, y=y, button=button, clickCount=1)
    time.sleep(0.05)
    cdp("Input.dispatchMouseEvent", session_id=session_id, type="mouseReleased", x=x, y=y, button=button, clickCount=1)


def material_type(x, y, text, settle=0.4, session_id=None):
    """Click a Material-style text input and insert text reliably.

    Pattern: material_click() → settle 400ms (focus commits, React controlled
    input syncs state) → Input.insertText. The settle is the difference between
    text sticking vs being silently dropped on Google Ads forms.

    Don't substitute click()+type_text() — the zero-gap click misses focus on
    Material inputs even though it works fine on plain <input> elements.

    See interaction-skills/material-ui.md."""
    material_click(x, y, session_id=session_id)
    time.sleep(settle)
    cdp("Input.insertText", session_id=session_id, text=text)


_KEYS = {  # key → (windowsVirtualKeyCode, code, text)
    "Enter": (13, "Enter", "\r"), "Tab": (9, "Tab", "\t"), "Backspace": (8, "Backspace", ""),
    "Escape": (27, "Escape", ""), "Delete": (46, "Delete", ""), " ": (32, "Space", " "),
    "ArrowLeft": (37, "ArrowLeft", ""), "ArrowUp": (38, "ArrowUp", ""),
    "ArrowRight": (39, "ArrowRight", ""), "ArrowDown": (40, "ArrowDown", ""),
    "Home": (36, "Home", ""), "End": (35, "End", ""),
    "PageUp": (33, "PageUp", ""), "PageDown": (34, "PageDown", ""),
}
def press_key(key, modifiers=0, session_id=None):
    """Modifiers bitfield: 1=Alt, 2=Ctrl, 4=Meta(Cmd), 8=Shift.
    Special keys (Enter, Tab, Arrow*, Backspace, etc.) carry their virtual key codes
    so listeners checking e.keyCode / e.key all fire."""
    vk, code, text = _KEYS.get(key, (ord(key[0]) if len(key) == 1 else 0, key, key if len(key) == 1 else ""))
    base = {"key": key, "code": code, "modifiers": modifiers, "windowsVirtualKeyCode": vk, "nativeVirtualKeyCode": vk}
    cdp("Input.dispatchKeyEvent", session_id=session_id, type="keyDown", **base, **({"text": text} if text else {}))
    if text and len(text) == 1:
        cdp("Input.dispatchKeyEvent", session_id=session_id, type="char", text=text, **{k: v for k, v in base.items() if k != "text"})
    cdp("Input.dispatchKeyEvent", session_id=session_id, type="keyUp", **base)

def scroll(x, y, dy=-300, dx=0, session_id=None):
    cdp("Input.dispatchMouseEvent", session_id=session_id, type="mouseWheel", x=x, y=y, deltaX=dx, deltaY=dy)


# --- visual ---
def screenshot(path="/tmp/shot.png", full=False, session_id=None):
    r = cdp("Page.captureScreenshot", session_id=session_id, format="png", captureBeyondViewport=full)
    open(path, "wb").write(base64.b64decode(r["data"]))
    return path


# --- tabs ---
def list_tabs(include_chrome=True):
    out = []
    for t in cdp("Target.getTargets")["targetInfos"]:
        if t["type"] != "page": continue
        url = t.get("url", "")
        if not include_chrome and url.startswith(INTERNAL): continue
        out.append({"targetId": t["targetId"], "title": t.get("title", ""), "url": url})
    return out

def current_tab():
    t = cdp("Target.getTargetInfo").get("targetInfo", {})
    return {"targetId": t.get("targetId"), "url": t.get("url", ""), "title": t.get("title", "")}

def current_session():
    return _send({"meta": "session"}).get("session_id")

def list_sessions():
    return _send({"meta": "list_sessions"})

def _mark_tab():
    """Prepend 🟢 to tab title so the user can see which tab the agent controls."""
    try: cdp("Runtime.evaluate", expression="if(!document.title.startsWith('\U0001F7E2'))document.title='\U0001F7E2 '+document.title")
    except Exception: pass

def switch_tab(target_id):
    # Unmark old tab
    try: cdp("Runtime.evaluate", expression="if(document.title.startsWith('\U0001F7E2 '))document.title=document.title.slice(2)")
    except Exception: pass
    cdp("Target.activateTarget", targetId=target_id)
    sid = cdp("Target.attachToTarget", targetId=target_id, flatten=True)["sessionId"]
    _send({"meta": "set_session", "session_id": sid})


# --- cleanup ---
def close_tab(target_id):
    """Close a tab by targetId. CDP Target.closeTarget. Returns True on success.

    Use to clean up tabs you opened for a task. Always close tabs you opened
    once you're done — leaving them open clutters the user's browser and
    leaks memory if many are opened over a long session.

    Pattern:

        opened_targets = []
        for slide in slides:
            new_tab("https://example.com/")
            tid = list_tabs(include_chrome=False)[-1]["targetId"]
            opened_targets.append(tid)
            # ... do work ...

        for tid in opened_targets:
            close_tab(tid)
    """
    try:
        cdp("Target.closeTarget", targetId=target_id)
        return True
    except Exception:
        return False


def close_tabs_by_url(url_substring, dry_run=False):
    """Close every tab whose URL contains the given substring. Returns the list
    of targetIds closed (or that would be closed, if dry_run=True).

    Useful pattern after a multi-tab parallel task:

        # ... opened N chatgpt.com tabs, did work, saved outputs ...
        close_tabs_by_url("chatgpt.com/c/")
    """
    matches = [t for t in list_tabs(include_chrome=False) if url_substring in t.get("url", "")]
    if dry_run:
        return [t["targetId"] for t in matches]
    closed = []
    for t in matches:
        if close_tab(t["targetId"]):
            closed.append(t["targetId"])
    return closed
    _mark_tab()
    return sid

def attach_tab(target_id, make_current=False):
    return _send({"meta": "attach_target", "target_id": target_id, "make_current": make_current}).get("session_id")

def detach_session(session_id):
    return _send({"meta": "detach_session", "session_id": session_id})

def new_tab(url="about:blank"):
    # Always create blank, then goto: passing url to createTarget races with
    # attach, so the brief about:blank is "complete" by the time the caller
    # polls and wait_for_load() returns before navigation actually starts.
    tid = cdp("Target.createTarget", url="about:blank")["targetId"]
    switch_tab(tid)
    if url != "about:blank":
        goto(url)
    return tid

def ensure_real_tab(prefer_url_substr=None, warn_on_switch=True):
    """Switch to a real user tab if current is chrome:// / internal / stale.

    `prefer_url_substr`: if given, prefer a tab whose URL contains this string
    over the first tab in list_tabs order. This avoids the silent footgun
    where ensure_real_tab() grabs an unrelated tab (e.g. you have CF + Stripe
    + Sentry open, and just navigated to CF, but ensure_real_tab picks Stripe
    because that's whatever Chrome reports first).

    `warn_on_switch`: print a one-line warning to stderr when we switch away
    from the currently-attached tab. Helpful for debugging "why am I suddenly
    on the wrong page" silent swaps. Pass False if you intentionally want a
    fresh real tab without ceremony.
    """
    tabs = list_tabs(include_chrome=False)
    if not tabs:
        return None
    try:
        cur = current_tab()
        cur_url = cur.get("url", "") if cur else ""
        if cur_url and not cur_url.startswith(INTERNAL):
            # Already on a real tab. If a preference was given and it matches,
            # or no preference was given, stay put.
            if not prefer_url_substr or prefer_url_substr in cur_url:
                return cur
    except Exception:
        cur_url = ""
    # Pick target: matching preference if any, else first real tab.
    target = None
    if prefer_url_substr:
        target = next((t for t in tabs if prefer_url_substr in t.get("url", "")), None)
    if target is None:
        target = tabs[0]
    if warn_on_switch and cur_url and cur_url != target.get("url", ""):
        import sys
        print(
            f"[browser-harness] ensure_real_tab: switching {cur_url!r} -> {target.get('url','')!r}",
            file=sys.stderr,
        )
    switch_tab(target["targetId"])
    return target

def iframe_target(url_substr):
    """First iframe target whose URL contains `url_substr`. Use with js(..., target_id=...)."""
    for t in cdp("Target.getTargets")["targetInfos"]:
        if t["type"] == "iframe" and url_substr in t.get("url", ""):
            return t["targetId"]
    return None


# --- utility ---
def wait(seconds=1.0):
    time.sleep(seconds)

def wait_for_load(timeout=15.0, session_id=None):
    """Poll document.readyState == 'complete' or timeout."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if js("document.readyState", session_id=session_id) == "complete": return True
        time.sleep(0.3)
    return False

def js(expression, target_id=None, session_id=None):
    """Run JS in the attached tab (default) or inside an iframe target (via iframe_target()).

    Note: `Runtime.evaluate` returns the value of the LAST EXPRESSION in the
    script. Statements (`if`, `for`, `const x = 1`) don't produce completion
    values. Multi-statement scripts that need a return MUST be wrapped in an
    IIFE: `js("(() => { ... return foo; })()")`. Use `safe_js()` for an
    auto-wrapping variant that takes a function body and returns its result.
    """
    sid = session_id or (cdp("Target.attachToTarget", targetId=target_id, flatten=True)["sessionId"] if target_id else None)
    r = cdp("Runtime.evaluate", session_id=sid, expression=expression, returnByValue=True, awaitPromise=True)
    return r.get("result", {}).get("value")


def safe_js(body, target_id=None, session_id=None):
    """Run JS as a function body. Auto-wraps in an IIFE so multi-statement
    scripts can `return foo` naturally.

    Compare:
        js("const btns = document.querySelectorAll('button'); btns.length")
        # works because last expression is `btns.length`

        js("const btns = document.querySelectorAll('button'); if (btns.length) { 'yes' }")
        # returns None — `if` has no completion value

        safe_js("const btns = document.querySelectorAll('button'); if (btns.length) return 'yes'; return 'no';")
        # returns 'yes' or 'no'

    Async bodies are supported (the wrapper is `async`), so you can `await`
    fetch / Promise APIs from inside.
    """
    wrapped = "(async () => {\n" + body + "\n})()"
    return js(wrapped, target_id=target_id, session_id=session_id)


def browser_cookie_header(url=None, session_id=None):
    """Return a Cookie header for `url` using cookies from the attached browser.

    This is useful when a site is already authenticated in Chrome but the payload
    is too large or awkward to send through Runtime.evaluate/fetch in the page.
    """
    target_url = url or page_info(session_id=session_id).get("url")
    if not target_url:
        raise RuntimeError("browser_cookie_header: no URL available")
    cookies = cdp("Network.getCookies", session_id=session_id, urls=[target_url]).get("cookies", []) or []
    return "; ".join(f"{c['name']}={c['value']}" for c in cookies)


def browser_json_request(path, method="GET", payload=None, base_url=None, headers=None,
                         session_id=None, timeout=30.0):
    """Send an authenticated JSON request using the active browser tab's cookies.

    `path` may be absolute or same-origin relative. Returns
    {status, ok, headers, text, json}. This avoids CDP message-size limits for
    large API payloads while preserving the logged-in browser session.
    """
    info = page_info(session_id=session_id)
    current_url = info.get("url", "")
    if base_url is None:
        parsed = urlparse(current_url)
        if not parsed.scheme or not parsed.netloc:
            raise RuntimeError("browser_json_request: current tab has no HTTP origin")
        base_url = f"{parsed.scheme}://{parsed.netloc}"
    url = path if path.startswith(("http://", "https://")) else base_url.rstrip("/") + "/" + path.lstrip("/")
    req_headers = {
        "Accept": "application/json, text/plain, */*",
        "Cookie": browser_cookie_header(url, session_id=session_id),
    }
    if payload is not None:
        req_headers["Content-Type"] = "application/json"
    if headers:
        req_headers.update(headers)
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method.upper())
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            text = resp.read().decode()
            status = resp.status
            resp_headers = dict(resp.headers.items())
    except urllib.error.HTTPError as e:
        text = e.read().decode()
        status = e.code
        resp_headers = dict(e.headers.items())
    parsed_json = None
    try:
        parsed_json = json.loads(text)
    except Exception:
        pass
    return {
        "status": status,
        "ok": 200 <= status < 300,
        "headers": resp_headers,
        "text": text,
        "json": parsed_json,
    }


_KC = {"Enter": 13, "Tab": 9, "Escape": 27, "Backspace": 8, " ": 32, "ArrowLeft": 37, "ArrowUp": 38, "ArrowRight": 39, "ArrowDown": 40}


def dispatch_key(selector, key="Enter", event="keypress", session_id=None):
    """Dispatch a DOM KeyboardEvent on the matched element.

    Use this when a site reacts to synthetic DOM key events on an element more reliably
    than to raw CDP input events.
    """
    kc = _KC.get(key, ord(key) if len(key) == 1 else 0)
    js(
        f"(()=>{{const e=document.querySelector({json.dumps(selector)});if(e){{e.focus();e.dispatchEvent(new KeyboardEvent({json.dumps(event)},{{key:{json.dumps(key)},code:{json.dumps(key)},keyCode:{kc},which:{kc},bubbles:true}}));}}}})()"
        ,
        session_id=session_id
    )

def upload_file(selector, path, session_id=None):
    """Set files on a file input via CDP DOM.setFileInputFiles. `path` is an absolute filepath (use tempfile.mkstemp if needed)."""
    doc = cdp("DOM.getDocument", session_id=session_id, depth=-1)
    nid = cdp("DOM.querySelector", session_id=session_id, nodeId=doc["root"]["nodeId"], selector=selector)["nodeId"]
    if not nid: raise RuntimeError(f"no element for {selector}")
    cdp("DOM.setFileInputFiles", session_id=session_id, files=[path] if isinstance(path, str) else list(path), nodeId=nid)

# --- stealth / anti-bot ---
_STEALTH_JS = r"""
(() => {
  try { Object.defineProperty(navigator, 'webdriver', { get: () => undefined }); } catch(e) {}
  try {
    Object.defineProperty(navigator, 'plugins', {
      get: () => [{ name: 'Chrome PDF Plugin' }, { name: 'Chrome PDF Viewer' }, { name: 'Native Client' }]
    });
  } catch(e) {}
  try { Object.defineProperty(navigator, 'languages', { get: () => ['en-US', 'en'] }); } catch(e) {}
  try {
    window.chrome = window.chrome || { runtime: {}, loadTimes: function(){}, csi: function(){} };
  } catch(e) {}
  try {
    const originalQuery = window.navigator.permissions && window.navigator.permissions.query;
    if (originalQuery) {
      window.navigator.permissions.query = (params) => (
        params && params.name === 'notifications'
          ? Promise.resolve({ state: Notification.permission })
          : originalQuery(params)
      );
    }
  } catch(e) {}
  try {
    const getParameter = WebGLRenderingContext.prototype.getParameter;
    WebGLRenderingContext.prototype.getParameter = function(parameter) {
      if (parameter === 37445) return 'Intel Inc.';
      if (parameter === 37446) return 'Intel Iris OpenGL Engine';
      return getParameter.call(this, parameter);
    };
  } catch(e) {}
})();
"""

# Real-Chrome desktop UA template; major version interpolated from `chrome --version` once cached.
_UA_TEMPLATE = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{major}.0.0.0 Safari/537.36"
_chrome_major_cache = None

def _chrome_major():
    """Detect installed Chrome major version (cached). Falls back to 144."""
    global _chrome_major_cache
    if _chrome_major_cache is not None:
        return _chrome_major_cache
    import subprocess
    candidates = [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "google-chrome", "chromium", "chrome",
    ]
    for c in candidates:
        try:
            out = subprocess.run([c, "--version"], capture_output=True, text=True, timeout=3).stdout
            for tok in out.split():
                if tok.split(".")[0].isdigit() and int(tok.split(".")[0]) >= 90:
                    _chrome_major_cache = tok.split(".")[0]
                    return _chrome_major_cache
        except Exception:
            continue
    _chrome_major_cache = "144"
    return _chrome_major_cache

def stealth_patch(session_id=None, viewport=(1440, 900), ua=None):
    """Apply pre-navigation stealth patches to the current (or given) session.

    Call BEFORE the first `goto`/`new_tab` navigation in a session — the script is
    installed via `Page.addScriptToEvaluateOnNewDocument` so it runs in every new
    document the session loads. Strips obvious headless-Chrome tells (navigator.webdriver,
    empty plugins, `HeadlessChrome` UA), spoofs WebGL vendor/renderer, sets a real
    desktop viewport, and overrides the User-Agent to a non-headless Chrome string.

    Returns the script identifier (str) from CDP — pass to Page.removeScriptToEvaluateOnNewDocument
    if you need to revert.
    """
    cdp("Page.enable", session_id=session_id)
    r = cdp("Page.addScriptToEvaluateOnNewDocument", session_id=session_id, source=_STEALTH_JS)
    real_ua = ua or _UA_TEMPLATE.format(major=_chrome_major())
    try:
        cdp("Network.enable", session_id=session_id)
        cdp("Network.setUserAgentOverride", session_id=session_id,
            userAgent=real_ua, acceptLanguage="en-US,en;q=0.9", platform="MacIntel")
    except Exception:
        pass
    try:
        w, h = viewport
        cdp("Emulation.setDeviceMetricsOverride", session_id=session_id,
            width=w, height=h, deviceScaleFactor=1, mobile=False)
    except Exception:
        pass
    return r.get("identifier")


# --- anti-bot challenge detection ---
def _cookies(session_id=None):
    try:
        return cdp("Network.getCookies", session_id=session_id).get("cookies", []) or []
    except Exception:
        return []

def is_blocked(session_id=None, screenshot_dir="/tmp"):
    """Detect known anti-bot challenge pages on the current/given session.

    Returns dict {vendor, challenge_type, evidence, screenshot_path} on detection,
    or None if no challenge is rendered. Vendor detection covers DataDome,
    Cloudflare Turnstile, hCaptcha, reCAPTCHA, PerimeterX, Akamai (active block),
    plus a generic 403/429-with-tiny-body fallback.

    Use after every navigation against an unfamiliar / scraping-hostile origin —
    if it returns a dict, do NOT continue automation; route per
    `domain-skills/datadome-blocked.md` (escalate to /chrome, change target, or solver).
    """
    try:
        info = page_info(session_id=session_id)
    except Exception:
        info = {}
    url = info.get("url", "") if isinstance(info, dict) else ""
    # Pull body text + iframe srcs + script srcs in one round-trip.
    probe = js(
        "JSON.stringify({"
        "txt:(document.body&&document.body.innerText||'').slice(0,4000),"
        "frames:[...document.querySelectorAll('iframe')].map(f=>f.src||''),"
        "scripts:[...document.querySelectorAll('script')].map(s=>s.src||''),"
        "html_len:(document.documentElement&&document.documentElement.outerHTML||'').length,"
        "title:document.title})",
        session_id=session_id,
    )
    try:
        d = json.loads(probe) if probe else {}
    except Exception:
        d = {}
    txt = (d.get("txt") or "")
    txt_l = txt.lower()
    frames = d.get("frames") or []
    scripts = d.get("scripts") or []
    title = (d.get("title") or "").lower()
    html_len = int(d.get("html_len") or 0)
    cookies = _cookies(session_id=session_id)
    cookie_names = {c.get("name", ""): c.get("value", "") for c in cookies}

    def _shot(tag):
        try:
            p = f"{screenshot_dir.rstrip('/')}/blocked-{tag}-{int(time.time())}.png"
            screenshot(path=p, session_id=session_id)
            return p
        except Exception:
            return None

    # DataDome
    for f in frames:
        if "geo.captcha-delivery.com" in f or "captcha-delivery.com" in f:
            return {"vendor": "DataDome", "challenge_type": "captcha-iframe",
                    "evidence": f"iframe src={f}", "screenshot_path": _shot("datadome")}
    if "datadome" in txt_l or "datadome" in cookie_names:
        return {"vendor": "DataDome", "challenge_type": "page-or-cookie",
                "evidence": ("cookie:datadome" if "datadome" in cookie_names else "body:datadome"),
                "screenshot_path": _shot("datadome")}

    # Cloudflare (Turnstile / managed challenge)
    for f in frames:
        if "challenges.cloudflare.com" in f:
            return {"vendor": "Cloudflare", "challenge_type": "turnstile",
                    "evidence": f"iframe src={f}", "screenshot_path": _shot("cloudflare")}
    if "just a moment" in txt_l or "verifying you are human" in txt_l or "checking your browser" in txt_l:
        return {"vendor": "Cloudflare", "challenge_type": "interstitial",
                "evidence": f"body matched cloudflare interstitial; title={title!r}",
                "screenshot_path": _shot("cloudflare")}

    # hCaptcha
    for f in frames:
        if "hcaptcha.com/captcha/" in f or "newassets.hcaptcha.com" in f:
            return {"vendor": "hCaptcha", "challenge_type": "iframe",
                    "evidence": f"iframe src={f}", "screenshot_path": _shot("hcaptcha")}

    # reCAPTCHA v2
    for f in frames:
        if "google.com/recaptcha" in f or "recaptcha.net/recaptcha" in f:
            return {"vendor": "reCAPTCHA", "challenge_type": "iframe",
                    "evidence": f"iframe src={f}", "screenshot_path": _shot("recaptcha")}

    # PerimeterX
    for s in scripts:
        if "perimeterx.net/captcha" in s or "px-cdn.net" in s or "px-cloud.net" in s:
            return {"vendor": "PerimeterX", "challenge_type": "captcha-script",
                    "evidence": f"script src={s}", "screenshot_path": _shot("perimeterx")}
    if "blocked because of suspicious activity" in txt_l or "press & hold" in txt_l:
        return {"vendor": "PerimeterX", "challenge_type": "press-and-hold",
                "evidence": "body matched press-and-hold copy",
                "screenshot_path": _shot("perimeterx")}

    # Akamai Bot Manager — _abck cookie with active-block sentinel
    abck = cookie_names.get("_abck", "")
    if abck and "~-1~" in abck:
        return {"vendor": "Akamai", "challenge_type": "_abck-active-block",
                "evidence": f"_abck contains ~-1~ (len={len(abck)})",
                "screenshot_path": _shot("akamai")}

    # Generic short-body 403/429 — title/body heuristic since CDP doesn't expose status here
    if html_len and html_len < 1024:
        for needle in ("access denied", "forbidden", "rate limit", "too many requests",
                       "request blocked", "you have been blocked"):
            if needle in txt_l or needle in title:
                return {"vendor": "Generic", "challenge_type": "short-body-block",
                        "evidence": f"html_len={html_len} matched {needle!r}",
                        "screenshot_path": _shot("generic")}

    return None


# --- human-like input ---
import random as _random

def human_pause(min_ms=400, max_ms=1500):
    """Randomized sleep — use between navigations / clicks to avoid timing-based fingerprints."""
    time.sleep(_random.uniform(min_ms, max_ms) / 1000.0)

def _bbox(selector, session_id=None):
    """Return {x, y, w, h, cx, cy} for a CSS selector via getBoundingClientRect, or None."""
    expr = (
        f"(()=>{{const e=document.querySelector({json.dumps(selector)});"
        "if(!e)return null;const r=e.getBoundingClientRect();"
        "return JSON.stringify({x:r.x,y:r.y,w:r.width,h:r.height,cx:r.x+r.width/2,cy:r.y+r.height/2});})()"
    )
    v = js(expr, session_id=session_id)
    if not v: return None
    try: return json.loads(v)
    except Exception: return None

def human_click(selector_or_xy, session_id=None):
    """Human-style click: mousemove to a randomized point near the target, pause, then click.

    Accepts either a CSS selector (str) or an (x, y) tuple. Some bot detectors require
    a mousemove event before a click is considered legitimate."""
    if isinstance(selector_or_xy, str):
        b = _bbox(selector_or_xy, session_id=session_id)
        if not b:
            raise RuntimeError(f"human_click: no element for {selector_or_xy}")
        # Random point inside the inner 60% of the element to avoid edge misses.
        jx = (_random.random() - 0.5) * b["w"] * 0.6
        jy = (_random.random() - 0.5) * b["h"] * 0.6
        x, y = b["cx"] + jx, b["cy"] + jy
    else:
        x, y = selector_or_xy
    # Two-step move so a `mousemove` listener observes a non-zero delta.
    cdp("Input.dispatchMouseEvent", session_id=session_id, type="mouseMoved",
        x=max(0, x - _random.uniform(40, 120)), y=max(0, y - _random.uniform(20, 80)))
    human_pause(40, 140)
    cdp("Input.dispatchMouseEvent", session_id=session_id, type="mouseMoved", x=x, y=y)
    human_pause(60, 180)
    cdp("Input.dispatchMouseEvent", session_id=session_id, type="mousePressed",
        x=x, y=y, button="left", clickCount=1)
    cdp("Input.dispatchMouseEvent", session_id=session_id, type="mouseReleased",
        x=x, y=y, button="left", clickCount=1)

def human_type(selector, text, session_id=None, min_ms=50, max_ms=150):
    """Per-character typing with randomized inter-key delay. Focuses `selector` first."""
    js(
        f"(()=>{{const e=document.querySelector({json.dumps(selector)});"
        "if(e){e.focus();}})()",
        session_id=session_id,
    )
    for ch in text:
        # Use insertText for printable chars; routes through IME path so input events fire.
        cdp("Input.insertText", session_id=session_id, text=ch)
        time.sleep(_random.uniform(min_ms, max_ms) / 1000.0)


def find_row_action(row_text, action_text="Add", session_id=None, target_id=None):
    """Find an action button (Add / Delete / Edit / Save / Remove) inside a
    table or list row whose text contains `row_text`. Returns a dict with
    {x, y, found, row_context} or {found: False, candidates: [...]}.

    Use case: a hostname list, contact list, integrations grid, or any table
    where each row has a generic action button. The buttons are indistinguishable
    from each other in the DOM — the row content is the differentiator.

    Strategy: find buttons matching `action_text`, walk up to a row-like ancestor,
    check if the ancestor text contains `row_text`. Return the visual center
    of the matching button so callers can do `click(**find_row_action(...))`.

    Example — pick the right "Add" link in a hostname picker:
        target = find_row_action("dastaanstories.com", "Add")
        if target["found"]:
            material_click(target["x"], target["y"])
        else:
            print("not found, candidates:", target["candidates"])
    """
    body = f"""
    const rowText = {row_text!r};
    const actionText = {action_text!r};
    const buttons = Array.from(document.querySelectorAll('button, a, [role=button]'));
    const candidates = buttons.filter(b => b.textContent.trim() === actionText);
    if (!candidates.length) {{
        return {{ found: false, candidates: [], reason: 'no buttons match action_text' }};
    }}
    const matches = [];
    for (const btn of candidates) {{
        let p = btn.parentElement;
        for (let depth = 0; depth < 8 && p; depth++) {{
            const txt = p.textContent || '';
            if (txt.includes(rowText) && txt.length < 500) {{
                const r = btn.getBoundingClientRect();
                if (r.width > 0 && r.height > 0) {{
                    matches.push({{
                        x: Math.round(r.left + r.width / 2),
                        y: Math.round(r.top + r.height / 2),
                        depth: depth,
                        row_context: txt.substring(0, 150).replace(/\\s+/g, ' ').trim(),
                    }});
                }}
                break;
            }}
            p = p.parentElement;
        }}
    }}
    if (!matches.length) {{
        return {{ found: false, candidates: candidates.length, reason: 'no row contains row_text' }};
    }}
    matches.sort((a, b) => a.depth - b.depth);
    return {{ found: true, ...matches[0], total_matches: matches.length }};
    """
    return safe_js(body, target_id=target_id, session_id=session_id) or {"found": False, "reason": "safe_js returned null"}


def http_get(url, headers=None, timeout=20.0):
    """Pure HTTP — no browser. Use for static pages / APIs. Wrap in ThreadPoolExecutor for bulk.

    When BROWSER_USE_API_KEY is set, routes through the fetch-use proxy (handles bot
    detection, residential proxies, retries). Falls back to local urllib otherwise."""
    if os.environ.get("BROWSER_USE_API_KEY"):
        try:
            from fetch_use import fetch_sync
            return fetch_sync(url, headers=headers, timeout_ms=int(timeout * 1000)).text
        except ImportError:
            pass
    import gzip
    h = {"User-Agent": "Mozilla/5.0", "Accept-Encoding": "gzip"}
    if headers: h.update(headers)
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout) as r:
        data = r.read()
        if r.headers.get("Content-Encoding") == "gzip": data = gzip.decompress(data)
        return data.decode()
