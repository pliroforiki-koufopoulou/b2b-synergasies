"""Αναζήτηση δημόσιων φορέων που πληρώνουν για εκπαίδευση υπολογιστών, από τη Διαύγεια (ανοιχτά δεδομένα).

Χρήση:  python scraper/diavgeia.py --months 24 --out out/sample.json
Δεν χρειάζεται κλειδί. Δεν γράφει πουθενά εκτός από το αρχείο εξόδου.
"""
import argparse, datetime as dt, json, re, time, unicodedata, urllib.parse, urllib.request

BASE = "https://diavgeia.gov.gr/opendata"
UA = {"User-Agent": "b2b-synergasies/0.2 (+https://github.com/pliroforiki-koufopoulou/b2b-synergasies)", "Accept": "application/json"}
# Τι ψάχνουμε στο θέμα της απόφασης
TERMS = ['"excel"', '"ecdl"', '"icdl"', '"microsoft office"', '"power bi"', '"ψηφιακών δεξιοτήτων"', '"χειρισμού ηλεκτρονικών υπολογιστών"', '"σεμινάριο πληροφορικής"']
TRAIN = re.compile(r"σεμιναρ|εκπαιδευσ|επιμορφωσ|καταρτισ|πιστοποιησ|συμμετοχ", re.I)
NOT_TRAINING = re.compile(r"προμηθει|αδει(ων|ες) χρησης|συνδρομ|αναλωσιμ|εκτυπωτ|τονερ|συντηρησ|προσληψ|διορισμ|προκηρυξ|πινακ(ας|ες) καταταξ|μοριοδοτ", re.I)
SPECIFIC = re.compile(r"excel|microsoft office|ms office|power bi|ecdl|icdl", re.I)


def plain(s):
    s = unicodedata.normalize("NFD", s or "")
    return "".join(c for c in s if unicodedata.category(c) != "Mn").lower()


def get(url, tries=3):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:
            if i == tries - 1:
                print("ΑΠΟΤΥΧΙΑ", url[:120], str(e)[:120])
                return None
            time.sleep(3 * (i + 1))


def windows(months):
    """Η Διαύγεια δέχεται έως 6 μήνες ανά ερώτημα, άρα σπάμε την περίοδο σε εξάμηνα."""
    end = dt.date.today()
    out = []
    while months > 0:
        start = end - dt.timedelta(days=182)
        out.append((start, end))
        end = start - dt.timedelta(days=1)
        months -= 6
    return out


def amount_of(d):
    best = None

    def walk(o):
        nonlocal best
        if isinstance(o, dict):
            a = o.get("amount")
            if isinstance(a, (int, float)) and a > 0:
                best = max(best or 0, float(a))
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(d.get("extraFieldValues") or {})
    return best


def to_date(v):
    try:
        return dt.datetime.fromtimestamp(int(v) / 1000, dt.timezone.utc).date().isoformat()
    except Exception:
        return str(v)[:10]


def search(months):
    seen, stats = {}, {"queries": 0, "raw": 0, "kept": 0, "per_term": {}, "dropped_examples": []}
    for term in TERMS:
        for start, end in windows(months):
            q = f"subject:{term} AND issueDate:[DT({start}T00:00:00) TO DT({end}T23:59:59)]"
            page = 0
            while page < 10:
                data = get(f"{BASE}/search/advanced.json?q={urllib.parse.quote(q)}&size=100&page={page}")
                stats["queries"] += 1
                decs = (data or {}).get("decisions") or []
                for d in decs:
                    stats["raw"] += 1
                    subj = d.get("subject") or ""
                    p = plain(subj)
                    if d.get("ada") in seen:
                        continue
                    if not TRAIN.search(p) or NOT_TRAINING.search(p):
                        if len(stats["dropped_examples"]) < 12:
                            stats["dropped_examples"].append(subj[:140])
                        continue
                    seen[d["ada"]] = {"ada": d["ada"], "org": d.get("organizationId"), "subject": subj.strip(), "date": to_date(d.get("issueDate")),
                                      "type": d.get("decisionTypeId"), "amount": amount_of(d), "specific": bool(SPECIFIC.search(p))}
                    stats["kept"] += 1
                    stats["per_term"][term] = stats["per_term"].get(term, 0) + 1
                total = ((data or {}).get("info") or {}).get("total") or 0
                page += 1
                time.sleep(0.4)
                if page * 100 >= total:
                    break
    return list(seen.values()), stats


def build(decisions, limit):
    by = {}
    for d in decisions:
        if d["org"]:
            by.setdefault(d["org"], []).append(d)
    today = dt.date.today()
    rows = []
    for org, ds in by.items():
        ds.sort(key=lambda x: x["date"], reverse=True)
        last = ds[0]["date"]
        try:
            age = (today - dt.date.fromisoformat(last)).days
        except Exception:
            age = 9999
        score = 40 + (20 if age <= 365 else 0) + (15 if len(ds) >= 2 else 0) + (15 if any(d["specific"] for d in ds) else 0)
        rows.append({"org": org, "n": len(ds), "last": last, "score": score, "decisions": ds})
    rows.sort(key=lambda r: (r["score"], r["last"]), reverse=True)
    out = []
    for r in rows[:limit]:
        o = get(f"{BASE}/organizations/{r['org']}.json") or {}
        time.sleep(0.3)
        has_contact = bool(o.get("website") or o.get("odeManagerEmail"))
        total = sum(d["amount"] or 0 for d in r["decisions"])
        last = r["last"]
        reasons = [f"{r['n']} {'απόφαση' if r['n'] == 1 else 'αποφάσεις'} για εκπαίδευση υπολογιστών στη Διαύγεια, τελευταία στις {last[8:10]}/{last[5:7]}/{last[:4]}",
                   "Θέμα: " + r["decisions"][0]["subject"][:180]]
        if total:
            reasons.append(f"Ποσά που αναφέρονται στις αποφάσεις: {round(total)} € συνολικά")
        if o.get("supervisorLabel"):
            reasons.append("Εποπτεύεται από: " + o["supervisorLabel"])
        out.append({
            "name": o.get("label") or f"Φορέας {r['org']}", "sector": "ΜΚΟ & Δημόσιοι φορείς", "city": "", "size": "άγνωστο",
            "legal_form": o.get("category") or "", "afm": o.get("vatNumber") or "", "website": o.get("website") or "",
            "email": o.get("odeManagerEmail") or "", "score": min(100, r["score"] + (10 if has_contact else 0)), "reasons": reasons,
            "sources": [f"https://diavgeia.gov.gr/decision/view/{d['ada']}" for d in r["decisions"][:5]],
            "verified": True, "source": "diavgeia",
            "unverified": "Το email είναι του υπευθύνου Διαύγειας του φορέα, όχι απαραίτητα του υπευθύνου εκπαίδευσης. Η έδρα δεν δίνεται από τη Διαύγεια.",
        })
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--months", type=int, default=24)
    ap.add_argument("--limit", type=int, default=40)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    decisions, stats = search(a.months)
    rows = build(decisions, a.limit)
    stats["organizations_total"] = len({d["org"] for d in decisions})
    json.dump({"stats": stats, "prospects": rows}, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in stats.items() if k != "dropped_examples"}, ensure_ascii=False), len(rows))
