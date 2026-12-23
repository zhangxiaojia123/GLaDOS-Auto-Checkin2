import os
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


def push(sckey: str, title: str, text: str):
    if sckey:
        PushDeer(pushkey=sckey).send_text(title, desp=text)


def safe_json(resp):
    try:
        return resp.json()
    except Exception:
        return {}


def main():
    sckey = os.getenv("SENDKEY", "")
    cookies_env = os.getenv("COOKIES", "")
    cookies = [c.strip() for c in cookies_env.split("&") if c.strip()]

    if not cookies:
        push(sckey, "GLaDOS 签到", "❌ 未检测到 COOKIES")
        return

    session = requests.Session()
    ok = fail = repeat = 0
    lines = []

    for idx, cookie in enumerate(cookies, 1):
        headers = dict(HEADERS_BASE)
        headers["cookie"] = cookie

        email = "unknown"
        points = "-"
        days = "-"
        msg = ""

        try:
            r = session.post(
                CHECKIN_URL,
                headers=headers,
                data=json.dumps(PAYLOAD),
                timeout=TIMEOUT,
            )

            j = safe_json(r)
            msg = j.get("message", "")
            msg_lower = msg.lower()

            if j.get("code") == 0 and j.get("checkedIn"):
                # code 0 + checkedIn: points may be 0 on a repeat check-in
                if j.get("points"):
                    ok += 1
                    points = j.get("points", "-")
                    status = "✅ 成功"
                else:
                    repeat += 1
                    status = "🔁 已签到"
            elif "got" in msg_lower:
                ok += 1
                points = j.get("points", "-")
                status = "✅ 成功"
            elif "repeat" in msg_lower or "already" in msg_lower:
                repeat += 1
                status = "🔁 已签到"
            else:
                fail += 1
                status = f"❌ 失败（code={j.get('code')} {msg}）"

            # 状态接口（允许失败）
            s = session.get(STATUS_URL, headers=headers, timeout=TIMEOUT)
            sj = safe_json(s).get("data") or {}
            email = sj.get("email", email)
            if sj.get("leftDays") is not None:
                days = f"{int(float(sj['leftDays']))} 天"

        except Exception as e:
            fail += 1
            status = f"❌ 异常：{e}"

        lines.append(f"{idx}. {email} | {status} | P:{points} | 剩余:{days}")
        time.sleep(random.uniform(1, 2))

    if fail:
        title = "GLaDOS 签到失败 ❌"
    elif ok:
        title = "GLaDOS 签到成功 ✅"
    else:
        title = "GLaDOS 签到重复 🔁"
    content = "\n".join(lines)

    print(content)
    push(sckey, title, content)


if __name__ == "__main__":
    main()
