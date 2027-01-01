#!/usr/bin/env python3
"""Upis u Dosije preko fajlova (jeftino za Claude zadatak: ne prepisuje dokumente, samo šalje putanje).

1) Claude sačuva trenutno stanje baze: db_list analyses / meta / reviews s as_file=true (svaka strana jedan fajl).
2) python3 dosije_sync.py --analyses F1 [F2 ...] --meta F --reviews F --xdays F
   -> .sync/NNN_*.json (dokumenti) i .sync/manifest.json: serije za db_write_files (do 40 fajlova po seriji)
3) Claude za svaku seriju pozove db_write_files s tačno tim stavkama.
"""
import argparse
import datetime as dt
import glob
import json
import os
import shutil

import dosije_import as DI

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, ".sync")
TZ = DI.TZ
UPD = ("signals", "warnings", "htftTip", "cand", "reasoning", "xDraw", "xEst", "xLeagueDraw", "xLeague")


def read_list(paths):
    """Fajlovi iz db_list(as_file): jedan JSON po liniji {id, data, version, ...}."""
    out = {}
    for p in paths or []:
        with open(p, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    o = json.loads(line[line.find("{"):])
                except ValueError:
                    continue
                if o.get("id"):
                    out[o["id"]] = o
    return out


def xleagues_doc():
    """Tabela liga s najviše remija (meta/xleagues) iz data/league_draws.json; None bez podataka."""
    p = os.path.join(ROOT, "data", "league_draws.json")
    if not os.path.exists(p):
        return None
    import screener as S
    with open(p, encoding="utf-8") as f:
        d = json.load(f)
    with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
        cfg = json.load(f).get("leagues", [])
    scanned = {int(l["id"]) for l in cfg if l.get("id")} | {(l.get("cc"), (l.get("name") or "").lower()) for l in cfg}
    rows = []
    for r in (d.get("leagues") or {}).values():
        n = r.get("n") or 0
        if n < 100 or r.get("draw") is None:
            continue
        shr = (r["draw"] * n + 50 * 0.25) / (n + 50)
        cc = r.get("cc") or ""
        rows.append({"id": r["id"], "name": f"{S.COUNTRY.get(cc, cc)} · {r.get('name', '')}",
                     "draw": round(shr * 100, 1), "scoreDraw": round((r["draw"] - (r.get("nil") or 0)) * 100, 1),
                     "goals": r.get("goals"), "x": round(r["x"] * 100, 1) if r.get("x") is not None else None,
                     "xN": r.get("xN"), "n": n,
                     "scan": int(r["id"]) in scanned or (cc, (r.get("name") or "").lower()) in scanned})
    if not rows:
        return None
    avg = round(sum(x["draw"] for x in rows) / len(rows), 1)
    rows.sort(key=lambda x: -x["draw"])
    return {"leagues": rows[:40], "count": len(rows), "avg": avg, "topDraw": 28, "source": d.get("at")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--analyses", nargs="*", default=[])
    ap.add_argument("--meta", nargs="*", default=[])
    ap.add_argument("--reviews", nargs="*", default=[])
    ap.add_argument("--xdays", nargs="*", default=[])
    ap.add_argument("--today")
    a = ap.parse_args()
    plan = DI.build_plan(a.today)
    have = read_list(a.analyses)
    meta = read_list(a.meta)
    revs = read_list(a.reviews)
    xdays = read_list(a.xdays)
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT)
    ops, n = [], [0]

    def put(op, path, data, version=None):
        n[0] += 1
        fp = os.path.join(OUT, f"{n[0]:03d}_{path.replace('/', '__')}.json")
        with open(fp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        o = {"op": op, "path": path, "file_path": fp}
        if version:
            o["ifVersion"] = version
        ops.append(o)
    settled_ids = {s["path"].split("/", 1)[1] for s in plan["settle"]}
    created = updated = closed = 0
    for c in plan["create"]:
        doc_id = c["path"].split("/", 1)[1]
        if doc_id in settled_ids:
            continue
        cur = have.get(doc_id)
        if not cur:
            put("set", c["path"], c["data"])
            created += 1
        elif (cur["data"].get("status") or "pending") == "pending" and (cur["data"].get("run") or {}).get("screener"):
            put("update", c["path"], {k: c["data"][k] for k in UPD if k in c["data"]}, cur["version"])
            updated += 1
    for s in plan["settle"]:
        doc_id = s["path"].split("/", 1)[1]
        cur = have.get(doc_id)
        if cur and (cur["data"].get("status") or "pending") == "pending":
            put("update", s["path"], s["fields"], cur["version"])
            closed += 1
    # analize dana (review/*.json, zadnjih 7 dana)
    today = dt.date.fromisoformat(plan["today"])
    nrev = 0
    for p in sorted(glob.glob(os.path.join(ROOT, "review", "*.json"))):
        day = os.path.basename(p)[:10]
        if day < (today - dt.timedelta(days=7)).isoformat():
            continue
        with open(p, encoding="utf-8") as f:
            rv = json.load(f)
        cur = revs.get(day)
        if cur and cur["data"].get("generatedAt") == rv.get("generatedAt"):
            continue
        put("set", f"reviews/{day}", rv, cur["version"] if cur else None)
        nrev += 1
    # dnevne liste za tab 1/X · 2/X: jučer (rezultati), danas, sutra
    nday = 0
    for back in (-1, 0, 1):
        day = (today + dt.timedelta(days=back)).isoformat()
        p = os.path.join(ROOT, "board", f"{day}.json")
        if not os.path.exists(p):
            continue
        with open(p, encoding="utf-8") as f:
            bd = json.load(f)
        cur = xdays.get(day)
        if cur and cur["data"].get("generatedAt") == bd.get("generatedAt"):
            continue
        put("set", f"xdays/{day}", bd, cur["version"] if cur else None)
        nday += 1
    nlg = 0
    xl = xleagues_doc()
    curx = meta.get("xleagues")
    if xl and (not curx or curx["data"].get("source") != xl["source"]
               or [l.get("scan") for l in curx["data"].get("leagues", [])] != [l["scan"] for l in xl["leagues"]]):
        put("set", "meta/xleagues", xl, curx["version"] if curx else None)
        nlg = 1
    status = (f"ok: {created} upisano, {updated} osvježeno, {closed} zatvoreno, {nrev} analiza, {nday} dnevnih lista"
              + (", lige osvježene" if nlg else ""))
    sc = meta.get("scanner")
    fields = dict(plan["scanner"] or {})
    fields.update({"importAt": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                   "importStatus": status + ("" if plan["scanner"] else " (današnja pretraga još nije stigla)")})
    put("merge", "meta/scanner", fields, sc["version"] if sc else None)
    batches = [ops[i:i + 40] for i in range(0, len(ops), 40)]
    with open(os.path.join(OUT, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(batches, f, ensure_ascii=False, indent=1)
    tips = [f"{c['data']['home']} – {c['data']['away']} {c['data']['kickoff']} "
            f"{'prelaz u X' if c['data'].get('mode') == 'x' else 'PV/K'} {c['data']['htftTip']['sel']}"
            for c in plan["create"] if c["data"].get("htftTip") and c["data"].get("date") == plan["today"]]
    print(json.dumps({"manifest": os.path.join(OUT, "manifest.json"), "serija": len(batches), "status": status,
                      "prijedloziDanas": tips[:12]}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
