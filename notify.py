#!/usr/bin/env python3
"""Jutarnja Telegram poruka: PV/K prijedlozi i kandidati za danas, jučerašnji ishodi.

Treba samo GitHub secret TELEGRAM_BOT_TOKEN. Chat ID se nađe sam (iz zadnje poruke koju
si poslao botu) i čuva u kešu; može se zadati i kao secret TELEGRAM_CHAT_ID.
Zakazani pregled šalje jednom dnevno; ručno pokretanje (Run workflow) šalje uvijek.
"""
import datetime as dt
import html
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.abspath(__file__))
TZ = ZoneInfo("Europe/Sarajevo")
APP = "https://claude.ai/artifact/RT8qUK2yQhwFQPvVjxCL5M"
POT, MIN_TIP = 15, 20   # potencijalni: skor 15–19, PV/K prijedlog od 20
DAYS = ["pon", "uto", "sri", "čet", "pet", "sub", "ned"]


def load(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def tg(token, method, **params):
    data = urllib.parse.urlencode(params).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/{method}", data=data)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as err:
        # npr. 403 "Forbidden: bot was blocked by the user": u Telegramu otvori bota i dodirni Start / Unblock
        body = err.read().decode(errors="replace")[:300]
        print(f"Telegram {method} odbijen: {err.code} {body}")
        return {"ok": False, "error_code": err.code, "description": body}


def chat_id(token):
    cid = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if cid:
        return cid
    path = os.path.join(ROOT, ".cache", "telegram_chat.json")
    saved = load(path, {}) or {}
    try:
        upd = tg(token, "getUpdates").get("result", [])
    except Exception as e:  # noqa: BLE001
        print("getUpdates nije uspio:", e)
        upd = []
    for u in reversed(upd):
        msg = u.get("message") or u.get("edited_message") or {}
        if (msg.get("chat") or {}).get("id"):
            saved = {"id": msg["chat"]["id"]}
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(saved, f)
            break
    return saved.get("id")


def e(s):
    return html.escape(str(s or ""), quote=False)


def pl(n, one, few, many):
    if n % 10 == 1 and n % 100 != 11:
        return one
    return few if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else many


def pick(t):
    return t["sel"] + (f" ili {t['alt']}" if t.get("alt") else "")


def kick(d):
    """Redoslijed po vremenu: datum pa sat početka."""
    return (d.get("date") or "", d.get("kickoff") or "99:99")


def build(today):
    cand = load(os.path.join(ROOT, "candidates", f"{today.isoformat()}.json"), {}) or {}
    ms = sorted(cand.get("matches", []), key=lambda m: kick(m["doc"]))
    tips = [m for m in ms if m["doc"].get("htftTip")]
    rest = [m for m in ms if not m["doc"].get("htftTip") and m["doc"].get("cand")]
    out = [f"⚽ <b>Dosije · {DAYS[today.weekday()]} {today:%d.%m.}</b>",
           f"Pregledano {cand.get('analysed', 0)} {pl(cand.get('analysed', 0), 'utakmica', 'utakmice', 'utakmica')} "
           f"iz {cand.get('leagues', 0)} {pl(cand.get('leagues', 0), 'lige', 'lige', 'liga')}."]
    if tips:
        out.append("\n🎯 <b>PV/K prijedlozi</b>")
        for m in tips:
            d = m["doc"]
            out.append(f"• <b>{e(d['kickoff'])} {e(d['home'])} – {e(d['away'])}</b>\n"
                       f"  {e(d['league'])} · PV/K <b>{e(pick(d['htftTip']))}</b> · skor {d['htftTip']['score']}")
    else:
        out.append("\n🎯 Danas nema PV/K prijedloga.")
    pot = [m for m in rest if (m["doc"]["cand"].get("score") or 0) >= POT]
    low = [m for m in rest if (m["doc"]["cand"].get("score") or 0) < POT]
    if pot:
        out.append(f"\n🟡 <b>Potencijalni</b> (skor {POT}–{MIN_TIP - 1})")
        for m in pot:
            d, c = m["doc"], m["doc"]["cand"]
            out.append(f"• <b>{e(d['kickoff'])} {e(d['home'])} – {e(d['away'])}</b>\n"
                       f"  {e(d['league'])} · PV/K {e(pick(c))} · skor {c.get('score', '')}")
    if low:
        n_low = len(low)
        out.append(f"\n👀 <b>Kandidati</b> ({n_low})")
        low = sorted(sorted(low, key=lambda m: -(m["doc"]["cand"].get("score") or 0))[:10], key=lambda m: kick(m["doc"]))
        for m in low:
            d, c = m["doc"], m["doc"]["cand"]
            out.append(f"• {e(d['kickoff'])} {e(d['home'])} – {e(d['away'])} · {e(pick(c))} · {c.get('score', '')}")
        if n_low > 10:
            out.append(f"  … i još {n_low - 10} u Dosijeu")
    out.append(f'\n<a href="{APP}">Otvori Dosije</a>')
    text = "\n".join(out)
    return text if len(text) <= 4000 else text[:3990] + "…"


def build_upsets(today):
    cand = load(os.path.join(ROOT, "candidates", f"{today.isoformat()}.json"), {}) or {}
    ups = cand.get("upsets") or []
    if not ups:
        return None
    out = [f"💰 <b>Velike kvote · {DAYS[today.weekday()]} {today:%d.%m.}</b>",
           ""]
    for u in sorted(ups, key=kick):
        out.append(f"• <b>{e(u['kickoff'])} {e(u['home'])} – {e(u['away'])}</b>\n  {e(u['league'])} · "
                   f"Tip <b>{e(u['pick'])}</b> · kvota ~{u['estOdds']:.1f}".replace("~" + f"{u['estOdds']:.1f}", "~" + f"{u['estOdds']:.1f}".replace(".", ",")))
    st = cand.get("upsetStats") or {}
    if st.get("n"):
        out.append(f"\nDosad: {st['won']} od {st['n']} pogođeno (prosj. kvota ~{st['avgOdds']}).")
    else:
        out.append("\nNa odigranim utakmicama ovakvi tipovi su prolazili u oko 28% slučajeva (inače 22%). Rizično.")
    text = "\n".join(out)
    return text if len(text) <= 4000 else text[:3990] + "…"


def build_k2(today):
    cand = load(os.path.join(ROOT, "candidates", f"{today.isoformat()}.json"), {}) or {}
    ks = cand.get("k2") or []
    if not ks:
        return None
    out = [f"🏠 <b>3 za 3 · {DAYS[today.weekday()]} {today:%d.%m.}</b>",
           ""]
    for k in sorted(ks, key=kick):
        odds = f" · kvota ~{k['estOdds']:.2f}".replace(".", ",") if k.get("estOdds") else ""
        out.append(f"• <b>{e(k['kickoff'])} {e(k['home'])} – {e(k['away'])}</b>{' ⭐' if k.get('both') else ''}\n"
                   f"  {e(k['league'])} · Tip <b>1</b>{odds}")
    st = cand.get("k2Stats") or {}
    if st.get("n"):
        out.append(f"\nDosad: {st['won']} od {st['n']} pogođeno.")
    else:
        out.append("\nNa odigranim utakmicama domaćin je ovdje pobijedio u 65% slučajeva (po formi očekivano 47%), "
                   "ali na malom uzorku. ⭐ = i gost je dobio zadnji meč kod sebe.")
    text = "\n".join(out)
    return text if len(text) <= 4000 else text[:3990] + "…"


def build_x(today):
    cand = load(os.path.join(ROOT, "candidates", f"{today.isoformat()}.json"), {}) or {}
    xs = cand.get("xdocs") or []
    if not xs:
        return None
    tips = sorted([x for x in xs if x.get("tip")], key=lambda x: (not x.get("xLeague"), kick(x)))
    rest = sorted([x for x in xs if not x.get("tip")], key=lambda x: (not x.get("xLeague"), kick(x)))
    out = [f"🤝 <b>Prelaz u X · {DAYS[today.weekday()]} {today:%d.%m.}</b>",
           "1/X = domaćin vodi na poluvremenu, kraj neriješeno · 2/X = gost vodi, kraj neriješeno"]

    def row(x):
        lg = f" ({x['lD']}% remija)" if x.get("lD") is not None else ""
        return (f"• <b>{e(x['kickoff'])} {e(x['home'])} – {e(x['away'])}</b>{' ⭐' if x.get('xLeague') else ''}\n"
                f"  {e(x['league'])}{lg} · <b>{e(x['pick'])}</b> ili {e(x['alt'])} · prelaz u X ~{x['est']}% · remi ~{x['pD']}%")
    if tips:
        out.append("\n🎯 <b>Prijedlozi</b>")
        out += [row(x) for x in tips]
    if rest:
        out.append(f"\n👀 <b>Kandidati</b> ({len(rest)})")
        out += [row(x) for x in rest[:10]]
    st = cand.get("xStats") or {}
    if st.get("tips"):
        out.append(f"\nDosad prijedlozi: prelaz u X {st['tipX']} od {st['tips']}, tačan smjer {st['tipDir']}, "
                   f"neriješeno {st['tipDraw']}.")
    else:
        out.append("\nProsjek: 1/X ili 2/X završi oko 11% utakmica. Na odigranim utakmicama prijedlozi su imali "
                   "prelaz u X u oko 17% i remi u 35% slučajeva; smjer (1/X ili 2/X) pogađa oko pola tih.")
    out.append("⭐ = X liga: 28%+ remija u zadnje dvije sezone.")
    out.append(f'<a href="{APP}">Otvori Dosije</a>')
    text = "\n".join(out)
    return text if len(text) <= 4000 else text[:3990] + "…"


def build_review(day=None):
    """Večernja analiza: ponuđene utakmice dana, pogođeno ili promašeno i zašto, i šta je model naučio."""
    files = sorted(f for f in os.listdir(os.path.join(ROOT, "review")) if f.endswith(".json")) \
        if os.path.isdir(os.path.join(ROOT, "review")) else []
    if day:
        files = [f for f in files if f[:10] <= day.isoformat()]
    if not files:
        return None, None
    rev = load(os.path.join(ROOT, "review", files[-1]), {}) or {}
    d = dt.date.fromisoformat(rev["date"])
    T, R = rev.get("totals") or {}, rev.get("rolling30") or {}
    its = rev.get("items") or []
    if not any(i["status"] in ("pogođen", "promašen", "drugi smjer") for i in its):
        return rev["date"], None        # još nijedan rezultat: ništa za analizu
    icon = {"pogođen": "✅", "promašen": "❌", "drugi smjer": "↔️", "čeka": "⏳", "odgođeno": "⏸", "bez poluvremena": "❔"}

    def res_txt(i):
        if not i.get("ft"):
            return ""
        return f" → {i['ft'].replace('-', ':')}" + (f" (PV {i['ht'].replace('-', ':')})" if i.get("ht") else "")

    def line(i, why=True):
        w = f" · {e(i['why'])}" if why and i.get("why") and i["status"] != "pogođen" else ""
        return f"{icon.get(i['status'], '•')} <b>{e(i['match'])}</b> {e(i['sel'])}{res_txt(i)}{w}"

    def frac(t):
        return f"{t.get('hit', 0)}/{t.get('n', 0)}" if t.get("n") else "—"
    out = [f"📊 <b>Analiza dana · {DAYS[d.weekday()]} {d:%d.%m.}</b>"]
    for cat, head, tk, ck in (("pvk", "🎯 PV/K", "pvkTips", "pvkCand"), ("x", "🤝 Prelaz u X", "xTips", "xCand")):
        g = [i for i in its if i["cat"] == cat]
        if not g:
            continue
        extra = f" · remi {T[tk]['draw'] + T[ck]['draw']}" if cat == "x" and (T[tk]["n"] + T[ck]["n"]) else ""
        out.append(f"\n{head}: prijedlozi {frac(T[tk])} · kandidati {frac(T[ck])}{extra}")
        out += [line(i) for i in g if i["tip"]]
        shown = [i for i in g if not i["tip"] and i["status"] in ("pogođen", "drugi smjer")]
        out += [line(i) for i in shown]
        rest = [i for i in g if not i["tip"] and i not in shown and i["status"] == "promašen"]
        if rest:
            out.append(f"   ostali kandidati: {len(rest)} promašeno")
    for cat, head, key in (("upset", "💰 Velike kvote", "upsets"), ("k2", "🏠 3 za 3", "k2")):
        g = [i for i in its if i["cat"] == cat]
        if g:
            hits = [i for i in g if i["status"] == "pogođen"]
            out.append(f"\n{head}: {frac(T[key])}" + ("".join(f"\n{line(i, False)}" for i in hits)))
    if rev.get("pending"):
        out.append(f"\n⏳ Još bez rezultata: {rev['pending']} (upisuje se pri sljedećem pregledu)")
    if rev.get("lessons"):
        out.append("\n📚 <b>Šta je naučio</b>")
        out += [f"• {e(x)}" for x in rev["lessons"][:7]]
    if R:
        out.append(f"\n📈 Zadnjih 30 dana: PV/K prijedlozi {frac(R.get('pvkTips', {}))} · prelaz u X {frac(R.get('xTips', {}))}"
                   f" · velike kvote {frac(R.get('upsets', {}))} · 3 za 3 {frac(R.get('k2', {}))}")
    out.append(f'<a href="{APP}">Otvori Dosije</a>')
    text = "\n".join(out)
    return rev["date"], (text if len(text) <= 4000 else text[:3990] + "…")


def main():
    raw = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    m = re.search(r"\d{6,}:[A-Za-z0-9_-]{30,}", raw)
    token = m.group(0) if m else ""
    if not token:
        print("TELEGRAM_BOT_TOKEN nije postavljen ili ne liči na token (broj:slova).")
        return 0
    today = dt.datetime.now(TZ).date()
    mark = os.path.join(ROOT, "data", "telegram_sent.json")
    manual = os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch" or "--force" in sys.argv
    review = (os.environ.get("NOTIFY_MODE", "").strip() == "review")
    if not review and not manual and (load(mark, {}) or {}).get("date") == today.isoformat():
        print("Poruka za danas je već poslana.")
        return 0
    cid = chat_id(token)
    if not cid:
        print("Chat nije pronađen: pošalji botu bilo koju poruku (npr. /start) pa pokreni ponovo.")
        return 0
    # NOTIFY_MODE: all (jutarnji pregled), prelazi (dugme 1/2 · 2/1), x (dugme 1/X · 2/X), review (analiza dana)
    mode = os.environ.get("NOTIFY_MODE", "all").strip() or "all"
    if mode == "review":
        rmark = os.path.join(ROOT, "data", "review_sent.json")
        day, txt = build_review()
        if not txt:
            print("Nema analize dana.")
            return 0
        if not manual and (load(rmark, {}) or {}).get("date") == day:
            print("Analiza za", day, "je već poslana.")
            return 0
        r = tg(token, "sendMessage", chat_id=cid, text=txt, parse_mode="HTML", disable_web_page_preview="true")
        print("Analiza dana poslana:", r.get("ok"))
        if r.get("ok"):
            with open(rmark, "w", encoding="utf-8") as f:
                json.dump({"date": day}, f)
        return 0
    if mode == "x":
        txt = build_x(today) or (f"🤝 <b>Prelaz u X · {DAYS[today.weekday()]} {today:%d.%m.}</b>\n"
                                 "Danas nema kandidata za 1/X ili 2/X.")
        r = tg(token, "sendMessage", chat_id=cid, text=txt, parse_mode="HTML", disable_web_page_preview="true")
        print("Prelaz u X poslan:", r.get("ok"))
        return 0
    r = tg(token, "sendMessage", chat_id=cid, text=build(today), parse_mode="HTML", disable_web_page_preview="true")
    print("Poslano:", r.get("ok"))
    up = build_upsets(today)
    if up:
        r2 = tg(token, "sendMessage", chat_id=cid, text=up, parse_mode="HTML", disable_web_page_preview="true")
        print("Velike kvote poslane:", r2.get("ok"))
    k2 = build_k2(today)
    if k2:
        r3 = tg(token, "sendMessage", chat_id=cid, text=k2, parse_mode="HTML", disable_web_page_preview="true")
        print("3 za 3 poslano:", r3.get("ok"))
    if mode == "all":
        xm = build_x(today)
        if xm:
            r4 = tg(token, "sendMessage", chat_id=cid, text=xm, parse_mode="HTML", disable_web_page_preview="true")
            print("Prelaz u X poslan:", r4.get("ok"))
    if r.get("ok"):
        with open(mark, "w", encoding="utf-8") as f:
            json.dump({"date": today.isoformat()}, f)
    return 0


if __name__ == "__main__":
    if "--preview" in sys.argv:
        day = dt.date.fromisoformat(sys.argv[-1]) if sys.argv[-1][:2] == "20" else dt.datetime.now(TZ).date()
        print(build_review(day)[1] if "--review" in sys.argv else (build_x(day) if "--x" in sys.argv else build(day)))
    else:
        sys.exit(main())
