"""Δοκιμή πρόσβασης στη Διαύγεια: καταγράφει τη μορφή των απαντήσεων για να γραφτεί σωστά ο scraper."""
import json, sys, urllib.parse, urllib.request

BASE = "https://diavgeia.gov.gr/opendata"
UA = {"User-Agent": "b2b-synergasies-probe/0.1 (+https://github.com/pliroforiki-koufopoulou/b2b-synergasies)", "Accept": "application/json"}

def get(url):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except Exception as e:  # καταγράφουμε το σφάλμα αντί να σταματήσουμε
        return getattr(e, "code", 0), {"error": str(e)[:300]}

def trim(o, n=300):
    if isinstance(o, dict): return {k: trim(v, n) for k, v in list(o.items())[:40]}
    if isinstance(o, list): return [trim(v, n) for v in o[:3]]
    if isinstance(o, str): return o[:n]
    return o

q = urllib.parse.quote
variants = {
    "search_subject_param": f"{BASE}/search.json?subject={q('σεμινάριο excel')}&size=3",
    "search_term_param": f"{BASE}/search.json?term={q('σεμινάριο excel')}&size=3",
    "search_q_subject": f"{BASE}/search.json?q={q('subject:\"excel\"')}&size=3",
    "advanced_q_subject": f"{BASE}/search/advanced.json?q={q('subject:\"excel\"')}&size=3",
    "advanced_q_and_date": f"{BASE}/search/advanced.json?q={q('subject:\"εκπαίδευση\" AND subject:\"excel\" AND issueDate:[DT(2025-01-01T00:00:00) TO DT(2026-12-31T23:59:59)]')}&size=3",
    "types": f"{BASE}/types.json",
}
out = {}
first_org = None
for name, url in variants.items():
    status, data = get(url)
    rec = {"url": url, "status": status, "top_keys": list(data.keys()) if isinstance(data, dict) else type(data).__name__}
    if isinstance(data, dict):
        rec["info"] = data.get("info")
        decs = data.get("decisions")
        if decs:
            rec["first_keys"] = list(decs[0].keys())
            rec["sample"] = trim(decs)
            first_org = first_org or decs[0].get("organizationId")
        elif name == "types":
            rec["sample"] = trim(data, 120)
        else:
            rec["sample"] = trim(data)
    out[name] = rec
if first_org:
    status, data = get(f"{BASE}/organizations/{first_org}.json")
    out["organization_detail"] = {"status": status, "sample": trim(data)}
json.dump(out, open(sys.argv[1], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print({k: v["status"] for k, v in out.items()})
