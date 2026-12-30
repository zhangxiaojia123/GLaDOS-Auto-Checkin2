import os
import sys
import json
import time
import random
import requests
from pypushdeer import PushDeer


# Railgun is a GLaDOS backup domain; check-in endpoint and token must match it.
CHECKIN_URL = "https://railgun.info/api/user/checkin"
STATUS_URL = "https://railgun.info/api/user/status"

HEADERS_BASE = {
    "origin": "https://railgun.info",
    "referer": "https://railgun.info/console/checkin",
    # Keep the platform consistent with the browser used to log in
    # (macOS here); a mismatched platform is flagged as automated check-in.
    "user-agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "content-type": "application/json;charset=UTF-8",
}

PAYLOAD = {"token": "railgun.info"}
TIMEOUT = 10
MAX_ATTEMPTS = 3          # 1 initial try + 2 retries, network/5xx only
RETRY_BASE_DELAY = 5      # seconds, doubled each retry (5s, 10s) + jitter


def push(sckey: str, title: str, text: str):
    if sckey:
        PushDeer(pushkey=sckey).send_text(title, desp=text)


def safe_json(resp):
    try:
        return resp.json()
    except Exception:
        return {}


def mask_email(email: str) -> str:
    """Actions logs of a public repo are public; never print the full address."""
    if "@" not in email:
        return email
    name, domain = email.split("@", 1)
    return f"{name[:2]}***@{domain}" if len(name) > 2 else f"***@{domain}"


def classify(j: dict):
    """Return (kind, points, message); kind in ok / repeat / fail."""
    msg = j.get("message", "") or ""
    msg_lower = msg.lower()
    if j.get("code") == 0 and j.get("checkedIn"):
        # code 0 + checkedIn: points may be 0 on a repeat check-in
        if j.get("points"):
            return "ok", j.get("points", "-"), msg
        return "repeat", "-", msg
    if "got" in msg_lower:
        return "ok", j.get("points", "-"), msg
    if "repeat" in msg_lower or "already" in msg_lower:
        return "repeat", "-", msg
    return "fail", "-", msg


def checkin_once(session, headers):
    """One account, with bounded retries.

    Retries only transient failures (network error, HTTP 5xx). A definitive
    API answer (success / already checked in / auth or risk-control refusal)
    is returned immediately -- retrying those only adds risk-control signals.
    Returns (kind, points, detail) where detail explains failures.
    """
    last_detail = ""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            r = session.post(
                CHECKIN_URL,
                headers=headers,
                data=json.dumps(PAYLOAD),
                timeout=TIMEOUT,
            )
        except requests.RequestException as e:
            last_detail = f"网络异常（第{attempt}次）: {type(e).__name__}"
        else:
            if r.status_code >= 500:
                last_detail = f"HTTP {r.status_code}（第{attempt}次）"
            else:
                j = safe_json(r)
                kind, points, msg = classify(j)
                detail = "" if kind != "fail" else f"code={j.get('code')} {msg}".strip()
                return kind, points, detail
        if attempt < MAX_ATTEMPTS:
            time.sleep(RETRY_BASE_DELAY * (2 ** (attempt - 1)) + random.uniform(0, 2))
    return "fail", "-", f"重试 {MAX_ATTEMPTS} 次仍失败: {last_detail}"


def fetch_status(session, headers):
    """Best-effort account status; failure here never flips the check-in result."""
    try:
        s = session.get(STATUS_URL, headers=headers, timeout=TIMEOUT)
        sj = safe_json(s).get("data") or {}
    except Exception:
        return "unknown", "-"
    email = sj.get("email", "unknown")
    days = "-"
    if sj.get("leftDays") is not None:
        try:
            days = f"{int(float(sj['leftDays']))} 天"
        except (TypeError, ValueError):
            pass
    return email, days


def main() -> int:
    sckey = os.getenv("SENDKEY", "")
    cookies_env = os.getenv("COOKIES", "")
    cookies = [c.strip() for c in cookies_env.split("&") if c.strip()]

    if not cookies:
        push(sckey, "GLaDOS 签到", "❌ 未检测到 COOKIES")
        print("❌ 未检测到 COOKIES")
        return 1

    session = requests.Session()
    counts = {"ok": 0, "fail": 0, "repeat": 0}
    lines = []

    for idx, cookie in enumerate(cookies, 1):
        headers = dict(HEADERS_BASE)
        headers["cookie"] = cookie

        kind, points, detail = checkin_once(session, headers)
        counts[kind] += 1
        if kind == "ok":
            status = "✅ 成功"
        elif kind == "repeat":
            status = "🔁 已签到"
        else:
            status = f"❌ 失败（{detail}）"

        email, days = fetch_status(session, headers)
        lines.append(f"{idx}. {mask_email(email)} | {status} | P:{points} | 剩余:{days}")
        time.sleep(random.uniform(1, 2))

    if counts["fail"]:
        title = "GLaDOS 签到失败 ❌"
    elif counts["ok"]:
        title = "GLaDOS 签到成功 ✅"
    else:
        title = "GLaDOS 签到重复 🔁"
    content = "\n".join(lines)

    print(content)
    push(sckey, title, content)
    # Non-zero exit so the Actions run turns red on failure instead of
    # silently succeeding; the log-commit step uses if: always().
    return 1 if counts["fail"] else 0


if __name__ == "__main__":
    sys.exit(main())
