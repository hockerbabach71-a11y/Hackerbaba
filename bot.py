#!/usr/bin/env python3
import html, json, re, time, requests, smtplib, ssl
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.header import Header
from email.utils import formataddr
from config import *

import config as _cfg
GMAIL_USER = getattr(_cfg, "GMAIL_USER", "")
GMAIL_APP_PASSWORD = getattr(_cfg, "GMAIL_APP_PASSWORD", "").replace(" ", "")
MAIL_FROM_NAME = getattr(_cfg, "MAIL_FROM_NAME", "Store")
if "PASTE" in BOT_TOKEN or "PASTE" in BRIDGE_KEY or ADMIN_ID == 0 or "your-domain" in SITE_URL:
    raise SystemExit("Please edit config.py first: BOT_TOKEN, ADMIN_ID, CHAT_IDS, SITE_URL, BRIDGE_KEY")

API = "https://api.telegram.org/bot%s/" % BOT_TOKEN
BRIDGE = SITE_URL.rstrip("/") + "/bridge.php?i=1"   # ?i=1 skips InfinityFree's browser check
ADMIN_URL = SITE_URL.rstrip("/") + "/admin/index.php"
S = requests.Session()
S.headers["User-Agent"] = "Mozilla/5.0 (Linux; Android 13) HackerBabaBot/1.0"
FOOT = "\n━━━━━━━━━━━━━━\n⚡ <b>%s</b>  •  👑 Owner: <b>%s</b>" % (SITE_NAME, OWNER)

def tg(method, **p):
    try:
        return S.post(API + method, json=p, timeout=40).json()
    except Exception as e:
        print("Telegram error:", e)
        return {"ok": False}

def solve(html):
    """InfinityFree sometimes shows a JavaScript browser check. Solve it like a browser would."""
    m = re.findall(r'toNumbers\("([0-9a-f]+)"\)', html)
    if len(m) < 3:
        return None
    try:
        import pyaes
        k, iv, c = [bytes.fromhex(x) for x in m[:3]]
        cbc = pyaes.AESModeOfOperationCBC(k, iv=iv)
        return b"".join(bytes(cbc.decrypt(c[i:i + 16])) for i in range(0, len(c), 16)).hex()
    except Exception as e:
        print("Could not solve host check (pip install pyaes):", e)
        return None

def site(a, **d):
    global BRIDGE
    d.update(key=BRIDGE_KEY, a=a)
    for attempt in range(4):
        try:
            r = S.post(BRIDGE, data=d, timeout=25, allow_redirects=False)
        except Exception as e:
            print("Site error:", e)
            return None
        if r.status_code in (301, 302, 303, 307, 308):
            BRIDGE = r.headers.get("Location", BRIDGE)
            print("Redirected, now using:", BRIDGE, "(set SITE_URL to this address, https if shown)")
            continue
        try:
            j = r.json()
            if isinstance(j, dict) and j.get("error") and j["error"] not in ("forbidden", "unknown action"):
                print("Site error:", j["error"])
            return j
        except ValueError:
            tok = solve(r.text)
            if tok:
                S.cookies.set("__test", tok)
                continue
            print("Site returned non-JSON. HTTP %s. Start of reply: %r" % (r.status_code, r.text[:160].replace("\n", " ")))
            return None
    return None

def kb(buttons, url=True):
    rows = [[{"text": b["t"], "callback_data": b["d"]} for b in row] for row in (buttons or [])]
    if url:
        rows.append([{"text": "🛠 Open Admin Panel", "url": ADMIN_URL}])
    return {"inline_keyboard": rows}

def send(cid, text, buttons=None):
    r = tg("sendMessage", chat_id=cid, text=text, parse_mode="HTML",
           disable_web_page_preview=True, reply_markup=kb(buttons))
    if not r.get("ok"):
        r = tg("sendMessage", chat_id=cid, text=text, parse_mode="HTML",
               disable_web_page_preview=True, reply_markup=kb(buttons, url=False))
    if not r.get("ok"):
        print("Send failed:", r)
    return r.get("ok")

def flush():
    r = site("pull")
    if not r or not r.get("ok"):
        return
    done = []
    for it in r["items"]:
        btn = json.loads(it["buttons"]) if it.get("buttons") else None
        ok = False
        for cid in CHAT_IDS:
            ok = send(cid, it["text"], btn) or ok
        if ok:
            done.append(str(it["id"]))
    if done:
        site("ack", ids=",".join(done))

def flush_mail():
    if not GMAIL_USER or not GMAIL_APP_PASSWORD:
        return
    r = site("mailpull")
    if not r or not r.get("ok") or not r["items"]:
        return
    ok, bad = [], []
    try:
        srv = smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context(), timeout=30)
        srv.login(GMAIL_USER, GMAIL_APP_PASSWORD)
    except Exception as e:
        print("Gmail login failed (check app password):", e)
        return
    for it in r["items"]:
        try:
            msg = MIMEMultipart("alternative")
            msg["Subject"] = Header(it["subject"], "utf-8")
            msg["From"] = formataddr((str(Header(MAIL_FROM_NAME, "utf-8")), GMAIL_USER))
            msg["To"] = it["to_email"]
            msg.attach(MIMEText(re.sub(r"<[^>]+>", " ", it["body"]), "plain", "utf-8"))
            msg.attach(MIMEText(it["body"], "html", "utf-8"))
            srv.sendmail(GMAIL_USER, [it["to_email"]], msg.as_string())
            ok.append(str(it["id"]))
        except Exception as e:
            print("Mail error:", e)
            bad.append(str(it["id"]))
    try:
        srv.quit()
    except Exception:
        pass
    if ok:
        site("mailack", ids=",".join(ok))
    if bad:
        site("mailfail", ids=",".join(bad))

def money(x):
    return "৳%s" % (str(x).rstrip("0").rstrip(".") if "." in str(x) else x)

def cmd_stats(cid):
    r = site("stats")
    if not r or not r.get("ok"):
        return send(cid, "❌ Could not reach the website.")
    s = r["s"]
    send(cid, "📊 <b>Store Stats | স্ট্যাটাস</b>\n━━━━━━━━━━━━━━\n"
         "📅 <b>Today:</b> %s orders • %s\n🧾 <b>All time:</b> %s orders • %s\n"
         "👥 <b>Users:</b> %s\n⏳ <b>Pending orders:</b> %s\n💰 <b>Pending deposits:</b> %s (%s)" %
         (s["tc"], money(s["tr"]), s["oc"], money(s["orr"]), s["uc"], s["po"], s["pc"], money(s["ps"])) + FOOT)

def cmd_stock(cid):
    r = site("stock")
    if not r or not r.get("ok"):
        return send(cid, "❌ Could not reach the website.")
    lines = ["%s <b>%s</b> — 🔑 %s" % ("🚫" if int(x["s"]) == 0 else ("⚠️" if int(x["s"]) <= 2 else "📦"), x["n"], x["s"]) for x in r["rows"]]
    send(cid, "🔑 <b>Key Stock | কী স্টক</b>\n━━━━━━━━━━━━━━\n" + ("\n".join(lines) or "No plans yet.") + FOOT)

def cmd_pending(cid):
    r = site("pending")
    if not r or not r.get("ok"):
        return send(cid, "❌ Could not reach the website.")
    if not r["rows"]:
        return send(cid, "✅ No pending deposits." + FOOT)
    for d in r["rows"]:
        send(cid, "💰 <b>Pending Deposit #%s</b>\n👤 %s\n💵 %s via %s\n🔖 <code>%s</code>" % (d["id"], d["name"], money(d["amount"]), d["method"], d["trx_id"]),
             [[{"t": "✅ Approve", "d": "dok:%s" % d["id"]}, {"t": "❌ Reject", "d": "dno:%s" % d["id"]}]])

STATE = {}
def esc(x):
    return html.escape(str(x))

def card(cid, u):
    st = "✅ Active" if int(u["status"]) else "🚫 Banned"
    send(cid, "👤 <b>%s</b>\n━━━━━━━━━━━━━━\n📧 %s\n📱 %s\n👛 <b>Balance:</b> %s\n🧾 <b>Orders:</b> %s\n📌 <b>Status:</b> %s\n🆔 #%s" %
         (esc(u["name"]), esc(u["email"]), esc(u["phone"] or "—"), money(u["balance"]), u["orders"], st, u["id"]) + FOOT,
         [[{"t": "➕ Add Balance", "d": "uadd:%s" % u["id"]}, {"t": "➖ Deduct", "d": "usub:%s" % u["id"]}],
          [{"t": "🚫 Ban" if int(u["status"]) else "✅ Unban", "d": "uban:%s" % u["id"]}]])

def search(cid, q):
    r = site("finduser", q=q)
    if not r or not r.get("ok"):
        return send(cid, "❌ Could not reach the website.")
    if not r["rows"]:
        return send(cid, "❌ No user found for <b>%s</b>" % esc(q))
    if len(r["rows"]) == 1:
        return card(cid, r["rows"][0])
    send(cid, "🔎 <b>%d users found</b> — select one:" % len(r["rows"]),
         [[{"t": "%s — %s" % (u["name"], u["email"]), "d": "usr:%s" % u["id"]}] for u in r["rows"]])

def cmd_orders(cid):
    r = site("opending")
    if not r or not r.get("ok"):
        return send(cid, "❌ Could not reach the website.")
    if not r["rows"]:
        return send(cid, "✅ No pending orders." + FOOT)
    for o in r["rows"]:
        send(cid, "⏳ <b>Pending Order #%s</b>\n👤 %s (%s)\n📦 %s — %s\n💵 %s" % (o["id"], esc(o["name"]), esc(o["email"]), esc(o["product_name"]), esc(o["plan_label"]), money(o["price"])),
             [[{"t": "🔑 Give Key", "d": "oky:%s" % o["id"]}, {"t": "📦 Use Stock Key", "d": "oau:%s" % o["id"]}],
              [{"t": "❌ Cancel & Refund", "d": "ono:%s" % o["id"]}]])

def cmd_order(cid, oid):
    r = site("order", id=oid)
    if not r or not r.get("ok"):
        return send(cid, "❌ Order #%s not found." % esc(oid))
    o = r["o"]
    btn = None
    if o["status"] == "Pending":
        btn = [[{"t": "🔑 Give Key", "d": "oky:%s" % o["id"]}, {"t": "📦 Use Stock Key", "d": "oau:%s" % o["id"]}],
               [{"t": "❌ Cancel & Refund", "d": "ono:%s" % o["id"]}]]
    send(cid, "🧾 <b>Order #%s</b> — %s\\n👤 %s (%s)\\n📦 %s — %s\\n💵 %s\\n🕒 %s" % (o["id"], o["status"], esc(o["uname"]), esc(o["email"]), esc(o["product_name"]), esc(o["plan_label"]), money(o["price"]), o["created"]) + FOOT, btn)

def handle(u):
    if "callback_query" in u:
        c = u["callback_query"]
        qid = c["id"]
        if c["from"]["id"] != ADMIN_ID:
            tg("answerCallbackQuery", callback_query_id=qid, text="⛔ Only the owner can do this.", show_alert=True)
            return
        m = c.get("message") or {}
        cid = (m.get("chat") or {}).get("id", ADMIN_ID)
        act, _, i = c.get("data", "").partition(":")
        if not i.isdigit():
            tg("answerCallbackQuery", callback_query_id=qid)
            return
        if act in ("dok", "dno"):
            r = site("deposit", id=i, act="ok" if act == "dok" else "no")
            tg("answerCallbackQuery", callback_query_id=qid, text=(r or {}).get("msg", "Website unreachable"), show_alert=True)
            if m and r:
                tg("editMessageReplyMarkup", chat_id=cid, message_id=m["message_id"], reply_markup={"inline_keyboard": []})
        elif act == "oky":
            STATE[cid] = {"m": "key", "id": i}
            tg("answerCallbackQuery", callback_query_id=qid)
            send(cid, "✍️ Send the <b>key</b> for order #%s now.\n(/cancel to abort)" % i)
        elif act == "oau":
            r = site("ocomplete", id=i, key="")
            tg("answerCallbackQuery", callback_query_id=qid, text=(r or {}).get("msg", "Website unreachable"), show_alert=True)
            if m and r and r.get("ok"):
                tg("editMessageReplyMarkup", chat_id=cid, message_id=m["message_id"], reply_markup={"inline_keyboard": []})
        elif act == "ono":
            r = site("ocancel", id=i)
            tg("answerCallbackQuery", callback_query_id=qid, text=(r or {}).get("msg", "Website unreachable"), show_alert=True)
            if m and r:
                tg("editMessageReplyMarkup", chat_id=cid, message_id=m["message_id"], reply_markup={"inline_keyboard": []})
        elif act in ("pw", "pwx"):
            r = site("pwreset", id=i, act="ok" if act == "pw" else "no")
            tg("answerCallbackQuery", callback_query_id=qid, text=(r or {}).get("msg", "Website unreachable"), show_alert=True)
            if m and r:
                tg("editMessageReplyMarkup", chat_id=cid, message_id=m["message_id"], reply_markup={"inline_keyboard": []})
        elif act in ("uadd", "usub"):
            STATE[cid] = {"m": act, "id": i}
            tg("answerCallbackQuery", callback_query_id=qid)
            send(cid, "💵 Send the amount to <b>%s</b> (example: 100)\n(/cancel to abort)" % ("ADD" if act == "uadd" else "DEDUCT"))
        elif act == "uban":
            r = site("ban", id=i)
            tg("answerCallbackQuery", callback_query_id=qid, text=(r or {}).get("msg", "Website unreachable"), show_alert=True)
            r2 = site("user", id=i)
            if r2 and r2.get("ok"):
                card(cid, r2["u"])
        elif act == "usr":
            tg("answerCallbackQuery", callback_query_id=qid)
            r = site("user", id=i)
            if r and r.get("ok"):
                card(cid, r["u"])
        else:
            tg("answerCallbackQuery", callback_query_id=qid)
        return
    m = u.get("message")
    if not m or "text" not in m or m.get("from", {}).get("id") != ADMIN_ID:
        return
    text = m["text"].strip()
    cid = m["chat"]["id"]
    private = m["chat"].get("type") == "private"
    cmd = text.split()[0].split("@")[0].lower() if text.startswith("/") else ""
    if cmd == "/cancel":
        STATE.pop(cid, None)
        return send(cid, "✅ Cancelled.")
    if not cmd and cid in STATE:
        st = STATE.pop(cid)
        if st["m"] == "key":
            r = site("ocomplete", id=st["id"], key=text)
            tg("deleteMessage", chat_id=cid, message_id=m["message_id"])
            return send(cid, (r or {}).get("msg", "❌ Website unreachable"))
        try:
            amt = abs(float(text.replace(",", "")))
        except ValueError:
            return send(cid, "❌ That is not a number. Try again from the user card.")
        r = site("balance", id=st["id"], amt=amt if st["m"] == "uadd" else -amt)
        return send(cid, (r or {}).get("msg", "❌ Website unreachable"))
    if cmd in ("/start", "/help"):
        send(cid, "👋 <b>Welcome, %s!</b>\n\n📊 /stats — sales summary\n🔑 /stock — key stock\n⏳ /orders — pending orders (give key / cancel)\n💰 /pending — pending deposits (approve / reject)\n🔎 /user email — find a user, edit balance, ban/unban\n🧾 /order 1005 — find an order & take action\n\nIn private chat you can also just type an email, name or order ID." % OWNER + FOOT)
    elif cmd == "/stats":
        cmd_stats(cid)
    elif cmd == "/stock":
        cmd_stock(cid)
    elif cmd == "/pending":
        cmd_pending(cid)
    elif cmd == "/orders":
        cmd_orders(cid)
    elif cmd == "/order":
        arg = text.split()[1] if len(text.split()) > 1 else ""
        cmd_order(cid, arg) if arg.isdigit() else send(cid, "Usage: /order 1005")
    elif cmd == "/user":
        q = text[len(text.split()[0]):].strip()
        search(cid, q) if q else send(cid, "Usage: /user email@example.com")
    elif not cmd and private and text.isdigit() and len(text) >= 4:
        cmd_order(cid, text)
    elif not cmd and private and len(text) >= 3:
        search(cid, text)

def main():
    print("Hacker Baba bot started. Press Ctrl+C to stop.")
    off = None
    r = tg("getUpdates", offset=-1, timeout=0)
    if r.get("ok") and r["result"]:
        off = r["result"][-1]["update_id"] + 1
    last = 0
    while True:
        r = tg("getUpdates", offset=off, timeout=8, allowed_updates=["message", "callback_query"])
        if r.get("ok"):
            for u in r["result"]:
                off = u["update_id"] + 1
                try:
                    handle(u)
                except Exception as e:
                    print("Handler error:", e)
        else:
            print("getUpdates failed:", r.get("description", ""))
            time.sleep(5)
        if time.time() - last >= POLL_SECONDS:
            flush()
            flush_mail()
            last = time.time()

if __name__ == "__main__":
    main()
