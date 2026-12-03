"""Δοκιμή OpenStreetMap: πόσες εταιρείες με γραφεία υπάρχουν στο λεκανοπέδιο Αττικής και τι στοιχεία επικοινωνίας έχουν.

Χρήση:  python scraper/osm_sample.py out/sample.json
Δεν χρειάζεται κλειδί. Δεν γράφει πουθενά εκτός από το αρχείο εξόδου.
"""
import collections, json, sys, time, urllib.parse, urllib.request

ENDPOINTS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter", "https://overpass.private.coffee/api/interpreter"]
UA = {"User-Agent": "b2b-synergasies/0.3 (+https://github.com/pliroforiki-koufopoulou/b2b-synergasies)"}
BBOX = "37.80,23.55,38.15,23.95"  # λεκανοπέδιο Αττικής
QUERY = f"""[out:json][timeout:150];
(
  nwr["office"]({BBOX});
  nwr["man_made"="works"]["name"]({BBOX});
  nwr["industrial"]["name"]({BBOX});
);
out tags center;"""
# Είδη γραφείων που μας ενδιαφέρουν ως πιθανοί πελάτες εκπαίδευσης
WANTED = {"company", "logistics", "financial", "insurance", "accountant", "consulting", "tax_advisor", "advertising_agency", "engineer", "architect",
          "it", "telecommunication", "energy_supplier", "shipping_agent", "travel_agent", "estate_agent", "lawyer", "notary", "employment_agency",
          "research", "property_management", "construction_company", "financial_advisor", "yes", "coworking", "newspaper", "publisher", "transport"}


def fetch():
    body = urllib.parse.urlencode({"data": QUERY}).encode()
    errors = []
    for ep in ENDPOINTS:
        for attempt in range(2):
            try:
                with urllib.request.urlopen(urllib.request.Request(ep, data=body, headers=UA), timeout=200) as r:
                    return ep, json.loads(r.read().decode("utf-8")), errors
            except Exception as e:
                errors.append(f"{ep}: {str(e)[:120]}")
                time.sleep(8)
    return None, None, errors


def contact(t, *keys):
    for k in keys:
        if t.get(k):
            return t[k]
    return ""


if __name__ == "__main__":
    ep, data, errors = fetch()
    out = {"endpoint": ep, "errors": errors}
    if data:
        els = [e.get("tags", {}) for e in data.get("elements", [])]
        named = [t for t in els if t.get("name")]
        kinds = collections.Counter(t.get("office") or ("εργοστάσιο/βιομηχανία" if (t.get("man_made") or t.get("industrial")) else "?") for t in named)
        rows = []
        for t in named:
            kind = t.get("office") or "industrial"
            if t.get("office") and kind not in WANTED:
                continue
            rows.append({"name": t["name"], "kind": kind, "website": contact(t, "website", "contact:website", "url"),
                         "phone": contact(t, "phone", "contact:phone"), "email": contact(t, "email", "contact:email"),
                         "city": contact(t, "addr:city", "addr:suburb"), "street": (t.get("addr:street", "") + " " + t.get("addr:housenumber", "")).strip(),
                         "operator": t.get("operator", ""), "brand": t.get("brand", "")})
        full = [r for r in rows if r["website"] and (r["phone"] or r["email"])]
        out["stats"] = {
            "στοιχεία συνολικά": len(els), "με όνομα": len(named), "σχετικά είδη με όνομα": len(rows),
            "με ιστοσελίδα": sum(1 for r in rows if r["website"]), "με τηλέφωνο": sum(1 for r in rows if r["phone"]),
            "με email": sum(1 for r in rows if r["email"]), "με ιστοσελίδα και (τηλέφωνο ή email)": len(full),
            "είδη (top 25)": kinds.most_common(25),
        }
        full.sort(key=lambda r: r["name"])
        step = max(1, len(full) // 60)
        out["sample"] = full[::step][:60]
        out["sample_no_contact"] = [r for r in rows if not r["website"] and not r["phone"]][:15]
    json.dump(out, open(sys.argv[1], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps(out.get("stats", out), ensure_ascii=False)[:1500])
