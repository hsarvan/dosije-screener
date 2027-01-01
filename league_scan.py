#!/usr/bin/env python3
"""Koliko remija ima koja liga: zadnje dvije sezone iz FotMob rasporeda (jedna stranica po sezoni).

python league_scan.py  ->  data/league_draws.json
Lige: sve domaće lige iz data/available_leagues.json (bez kupova, ženskih i omladinskih) + lige iz config.json.
Za lige iz pregleda dodaje i prelaze u X (1/X, 2/X) iz uzoraka (ti mečevi imaju poluvrijeme).
"""
import glob
import json
import os
import re
import sys
import time

import screener as S

BAD = re.compile(r"cup|copa|pokal|coupe|ta[cç]a|coppa|beker|kupa|puchar|super ?cup|supercopa|supercoppa|shield|trophy|troph[ée]e|"
                 r"qualif|play-?off|playout|women|femen|femin|frauen|w-league|wsl|liga f\b|damallsvenskan|\(w\)|u1\d|u2\d|youth|"
                 r"reserve|primavera|junior|friendl|charity|kypello|pokalen|cupa|kubok|baraj|relegation|promotion|knockout|vase|"
                 r"amateur|juvenil|sub-?\d|ladies|vrouwen|kvinn|naisten|dames|kobiet|zene|žene|ženy|premier league 2|baller|"
                 r"torneo de verano|trofeo|campeones|championship$|superliga$", re.I)
SCORE = re.compile(r"^\s*(\d+)\s*-\s*(\d+)\s*$")


def season_stats(js):
    n = d = hw = aw = g = z = 0
    for m in ((js or {}).get("fixtures") or {}).get("allMatches") or []:
        st = m.get("status") or {}
        if not st.get("finished") or st.get("cancelled") or st.get("awarded"):
            continue
        sc = SCORE.match(str(st.get("scoreStr") or ""))
        if not sc:
            continue
        h, a = int(sc[1]), int(sc[2])
        n += 1
        g += h + a
        if h == a:
            d += 1
            z += h == 0
        elif h > a:
            hw += 1
        else:
            aw += 1
    return {"n": n, "d": d, "hw": hw, "aw": aw, "g": g, "z": z}


def scan(lg):
    js = S.get("leagues", id=lg["id"])
    if not js:
        return None
    seasons = js.get("allAvailableSeasons") or []
    out = {"cur": {"season": seasons[0] if seasons else None, **season_stats(js)}}
    if len(seasons) > 1:
        pj = S.get("leagues", id=lg["id"], season=seasons[1])
        out["prev"] = {"season": seasons[1], **season_stats(pj)}
    return out


def main():
    S.CFG = S.jload(os.path.join(S.ROOT, "config.json"), {})
    S.CFG["workers"] = 4
    av = S.jload(os.path.join(S.DATA, "available_leagues.json"), {})
    leagues = {}
    for cc, ls in av.items():
        for s in ls:
            i, name = s.split(" ", 1)
            if not BAD.search(name):
                leagues[int(i)] = {"id": int(i), "cc": cc, "name": name}
    have = set()
    for lg in S.CFG.get("leagues", []):
        if lg.get("id"):
            have.add(int(lg["id"]))
            leagues.setdefault(int(lg["id"]), {"id": int(lg["id"]), "cc": lg["cc"], "name": lg["name"]})
    lst = sorted(leagues.values(), key=lambda x: (x["cc"], x["id"]))
    print(f"lige: {len(lst)}", flush=True)
    res = S.pmap(scan, lst)
    # prelazi u X iz uzoraka (samo lige iz pregleda)
    xs = {}
    for p in glob.glob(os.path.join(S.DATA, "samples", "*.json")):
        for smp in S.jload(p, {}).values():
            o = str(smp.get("o") or "")
            if re.fullmatch(r"[12X]/[12X]", o):
                c = xs.setdefault(smp["lg"], [0, 0, 0])
                c[0] += 1
                c[1] += o in ("1/X", "2/X")
                c[2] += o[2] == "X"
    out = {}
    for lg, r in zip(lst, res):
        if not r:
            continue
        cur, prev = r.get("cur") or {}, r.get("prev") or {}
        n = cur.get("n", 0) + prev.get("n", 0)
        if n < 20:
            continue
        d = cur.get("d", 0) + prev.get("d", 0)
        g = cur.get("g", 0) + prev.get("g", 0)
        z = cur.get("z", 0) + prev.get("z", 0)
        row = {**lg, "inConfig": lg["id"] in have, "n": n, "draw": round(d / n, 4), "goals": round(g / n, 2),
               "nil": round(z / n, 4), "cur": cur, "prev": prev}
        x = xs.get(lg["id"])
        if x and x[0] >= 30:
            row["xN"], row["x"], row["xDraw"] = x[0], round(x[1] / x[0], 4), round(x[2] / x[0], 4)
        out[str(lg["id"])] = row
    S.jsave(os.path.join(S.DATA, "league_draws.json"),
            {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "leagues": out}, pretty=True)
    print(json.dumps({"lige": len(out), "pozivi": S.STATS["calls"], "greske": S.STATS["errors"],
                      "minuta": round((time.time() - S.T0) / 60, 1)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
