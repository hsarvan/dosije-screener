import json, re, urllib.request, gzip
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
urls = {
 "api_matches": "https://www.fotmob.com/api/data/matches?date=20261208",
 "api_team": "https://www.fotmob.com/api/data/teams?id=8456",
 "html_matches": "https://www.fotmob.com/?date=20261208",
 "html_league": "https://www.fotmob.com/leagues/48/fixtures/championship",
 "html_team": "https://www.fotmob.com/teams/8456/fixtures/manchester-city",
 "html_match": "https://www.fotmob.com/matches/brighton-vs-liverpool/1j6skndk#5981693",
}
out = {}
def keys(o, d=0, p=""):
    r = []
    if isinstance(o, dict) and d < 4:
        for k, v in o.items():
            r.append(f"{p}{k}:{type(v).__name__}{'['+str(len(v))+']' if isinstance(v,(list,dict)) else ''}")
            r += keys(v, d + 1, p + k + ".")
    return r
for n, u in urls.items():
    try:
        req = urllib.request.Request(u, headers={"User-Agent": UA, "Accept": "text/html,application/json", "Accept-Encoding": "gzip"})
        with urllib.request.urlopen(req, timeout=40) as r:
            raw = r.read(); code = r.status
        if raw[:2] == b"\x1f\x8b": raw = gzip.decompress(raw)
        t = raw.decode("utf-8", "replace")
        m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', t, re.S)
        info = {"code": code, "len": len(t)}
        if m:
            nd = json.loads(m.group(1)); info["next"] = keys(nd.get("props", {}).get("pageProps", {}))[:120]
            json.dump(nd, open(f"probe/{n}.json", "w"))
        info["ht_mentions"] = len(re.findall(r'halfTime|"HT"|htScore', t))
        out[n] = info
    except Exception as e:
        out[n] = {"err": repr(e)[:200]}
json.dump(out, open("probe/result.json", "w"), indent=1)
