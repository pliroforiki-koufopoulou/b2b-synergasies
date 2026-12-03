"""Μηχανισμός αναζήτησης εταιρειών για το dashboard «B2B Συνεργασίες».

Τι κάνει σε κάθε εκτέλεση:
1. Διαβάζει από το Supabase ποιες αναζητήσεις περιμένουν (κουμπί «Αναζήτηση τώρα») ή είναι εβδομαδιαίες και είναι Δευτέρα.
2. Παίρνει ιδιωτικές εταιρείες από το OpenStreetMap για την περιοχή της αναζήτησης.
3. Ανοίγει την ιστοσελίδα κάθε υποψήφιας εταιρείας για να βρει email και να ελέγξει ότι η σελίδα δουλεύει.
4. Αφαιρεί όσες υπάρχουν ήδη (CRM ή προηγούμενες αναζητήσεις), βαθμολογεί και γράφει τις καλύτερες στο Supabase.

Χρειάζεται τα SUPABASE_URL και SUPABASE_SERVICE_KEY ως μεταβλητές περιβάλλοντος. Χωρίς αυτά δεν κάνει τίποτα.
Δεν χρησιμοποιεί τεχνητή νοημοσύνη.
"""
import concurrent.futures, datetime as dt, json, os, re, sys, time, unicodedata, urllib.error, urllib.parse, urllib.request
from zoneinfo import ZoneInfo

SB_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SB_KEY = os.environ.get("SUPABASE_SERVICE_KEY", "")
UA = "b2b-synergasies/1.0 (+https://github.com/pliroforiki-koufopoulou/b2b-synergasies)"
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter", "https://overpass.private.coffee/api/interpreter",
            "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]
CACHE_DAYS = 7
REGIONS = {"αττικ": ("attica", "37.60,23.30,38.35,24.10"), "θεσσα": ("thessaloniki", "40.50,22.75,40.75,23.10"), "πατρα": ("patra", "38.15,21.65,38.33,21.85"),
           "ηρακλ": ("heraklion", "35.25,25.00,35.38,25.25"), "λαρισ": ("larisa", "39.58,22.35,39.69,22.48"), "βολος": ("volos", "39.32,22.88,39.42,23.00"),
           "ιωανν": ("ioannina", "39.60,20.78,39.72,20.92"), "χανια": ("chania", "35.46,23.95,35.55,24.10"), "καβαλ": ("kavala", "40.90,24.35,40.97,24.46"),
           "καλαμ": ("kalamata", "37.00,22.06,37.08,22.16"), "ροδος": ("rhodes", "36.38,28.16,36.47,28.26"), "χαλκι": ("chalkida", "38.43,23.56,38.50,23.66")}
ATHENS = ZoneInfo("Europe/Athens")


class SourceDown(RuntimeError):
    """Η πηγή δεν απάντησε. Είναι προσωρινό, άρα η αναζήτηση μένει σε αναμονή και ξαναδοκιμάζεται."""


EXCLUDE_KINDS = {"government", "diplomatic", "political_party", "association", "ngo", "educational_institution", "religion", "union", "foundation",
                 "charity", "quango", "administrative", "politician", "research", "coworking", "visa", "water_utility", "forestry", "harbour_master"}
EXCLUDE_NAME = re.compile(r"φροντιστηρι|ξενων γλωσσων|εκπαιδευτηρι|σχολη |σχολειο|πανεπιστημι|δημος |υπουργει|κεπ |εφορια|δ\.ο\.υ|κοινοτητα|συλλογος|σωματειο|ιατρειο|ενωση |ταμειο|επιμελητηρι|ομοσπονδια|εδυτε|δημοτικ", re.I)
KIND_LABEL = {"company": "Εταιρεία", "accountant": "Λογιστικό γραφείο", "insurance": "Ασφαλιστική", "energy_supplier": "Πάροχος ενέργειας",
              "architect": "Αρχιτεκτονικό γραφείο", "estate_agent": "Μεσιτικό γραφείο", "travel_agent": "Ταξιδιωτικό γραφείο", "it": "Πληροφορική",
              "lawyer": "Δικηγορικό γραφείο", "telecommunication": "Τηλεπικοινωνίες", "publisher": "Εκδόσεις", "transport": "Μεταφορές", "courier": "Ταχυμεταφορές",
              "advertising_agency": "Διαφήμιση", "engineer": "Τεχνικό γραφείο", "consulting": "Σύμβουλοι", "graphic_design": "Γραφιστικά", "logistics": "Logistics",
              "financial": "Χρηματοοικονομικά", "tax_advisor": "Φοροτεχνικό γραφείο", "notary": "Συμβολαιογραφείο", "employment_agency": "Εύρεση προσωπικού",
              "financial_advisor": "Οικονομικοί σύμβουλοι", "property_management": "Διαχείριση ακινήτων", "construction_company": "Κατασκευαστική",
              "shipping_agent": "Ναυτιλιακό πρακτορείο", "newspaper": "Μέσα ενημέρωσης", "industrial": "Βιομηχανία ή εργοστάσιο", "yes": "Γραφείο"}
SMALL_OFFICE = {"lawyer", "notary", "architect", "accountant", "tax_advisor", "estate_agent", "graphic_design", "yes"}
S_TRANSPORT, S_FOOD, S_ENERGY, S_HEALTH, S_RETAIL, S_SERVICES, S_IT = ("Μεταφορές, Ναυτιλία & Ταξίδια", "Εστίαση & Τρόφιμα", "Ενέργεια, Κατασκευή & Βιομηχανία",
                                                                "Υγεία & Φάρμακο", "Ξενοδοχεία & Λιανική", "Επαγγελματικές υπηρεσίες", "Πληροφορική (χαμηλή προτεραιότητα)")
IT_NAME = re.compile(r"software|πληροφορικ|informatic|web ?design|hosting|cyber|systems|συστηματα|computers|υπολογιστ|digital agency|\bseo\b|\bit\b")
NAME_SECTOR = [(re.compile(r"shipping|maritime|marine|ναυτιλ|tanker|yacht|travel|ταξιδ|logistic|cargo|μεταφορ|courier"), S_TRANSPORT),
               (re.compile(r"pharma|medical|ιατρ|φαρμ|health|υγει|clinic|κλινικ|diagnos|διαγνωστ|dental"), S_HEALTH),
               (re.compile(r"food|τροφ|bakery|αρτο|ζαχαρ|ποτα|beverage|catering|γαλακτ|κρεατ"), S_FOOD),
               (re.compile(r"hotel|ξενοδοχ|retail|καταστημ|fashion|ενδυμ"), S_RETAIL),
               (re.compile(r"energy|ενεργ|κατασκευ|construct|τεχνικη|βιομηχαν|metal|μεταλλ|steel|χαλυβ|plastic|πλαστικ|chemical|χημικ"), S_ENERGY)]
KIND_SECTOR = {"logistics": S_TRANSPORT, "transport": S_TRANSPORT, "courier": S_TRANSPORT, "shipping_agent": S_TRANSPORT, "travel_agent": S_TRANSPORT,
               "energy_supplier": S_ENERGY, "engineer": S_ENERGY, "construction_company": S_ENERGY, "industrial": S_ENERGY, "architect": S_ENERGY}
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
BAD_EMAIL = re.compile(r"\.(png|jpg|jpeg|gif|svg|webp|css|js)$|sentry|wixpress|example\.|domain\.|yourname|email@|@2x|noreply|no-reply", re.I)
CONTACT_HREF = re.compile(r'href=["\']([^"\']*(?:contact|epikoinonia|επικοινων)[^"\']*)["\']', re.I)
CAREERS = re.compile(r"careers|καριερα|θεσεις εργασιας|ανθρωπινο δυναμικο|join our team|work with us|human resources", re.I)


def plain(s):
    s = unicodedata.normalize("NFD", s or "")
    return "".join(c for c in s if unicodedata.category(c) != "Mn").lower()


def name_key(s):
    """Ίδιος κανόνας με το dashboard: πεζά, μόνο λατινικά, ελληνικά χωρίς τόνο και ψηφία."""
    return "".join(c for c in (s or "").lower() if c.isascii() and c.isalnum() or "α" <= c <= "ω")


def http(url, data=None, headers=None, method=None, timeout=30, limit=None):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, **(headers or {})}, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(limit) if limit else r.read()


def sb(path, method="GET", body=None, prefer=None):
    h = {"apikey": SB_KEY, "Authorization": "Bearer " + SB_KEY, "Content-Type": "application/json"}
    if prefer:
        h["Prefer"] = prefer
    try:
        raw = http(f"{SB_URL}/rest/v1/{path}", data=json.dumps(body).encode() if body is not None else None, headers=h, method=method)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Supabase {e.code} στο {path.split('?')[0]}: {e.read().decode('utf-8', 'ignore')[:200]}") from None
    return json.loads(raw) if raw else None


def set_status(**kw):
    cur = sb("config?key=eq.scraper_status&select=value")
    value = {**(cur[0]["value"] if cur else {}), **kw}
    sb("config?on_conflict=key", "POST", {"key": "scraper_status", "value": value, "updated_at": dt.datetime.now(dt.timezone.utc).isoformat()},
       prefer="resolution=merge-duplicates,return=minimal")


def overpass(bbox):
    q = f"""[out:json][timeout:110];(nwr["office"]({bbox});nwr["man_made"="works"]["name"]({bbox});nwr["industrial"]["name"]({bbox}););out tags center;"""
    body = urllib.parse.urlencode({"data": q}).encode()
    for rnd in range(2):
        for ep in OVERPASS:
            try:
                data = json.loads(http(ep, data=body, timeout=120))
                if isinstance(data.get("elements"), list) and data["elements"]:
                    return data["elements"]
                print("Κενή απάντηση από", ep)
            except Exception as e:
                print("Δεν απάντησε:", ep, str(e)[:100])
            time.sleep(6)
        time.sleep(20)
    raise SourceDown("Το OpenStreetMap δεν απάντησε αυτή τη στιγμή.")


def region_candidates(slug, bbox):
    """Παίρνει τις εταιρείες της περιοχής. Κρατά αντίγραφο στη βάση για 7 ημέρες, ώστε μια βλάβη της πηγής να μη σταματά την αναζήτηση."""
    row = sb(f"osm_cache?region=eq.{slug}&select=fetched_at,data")
    age = None
    if row:
        age = (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(row[0]["fetched_at"])).days
        if age < CACHE_DAYS:
            print(f"{slug}: από το αντίγραφο ({age} ημερών)")
            return row[0]["data"]
    try:
        data = candidates(overpass(bbox))
    except SourceDown:
        if row:
            print(f"{slug}: η πηγή δεν απάντησε, χρησιμοποιείται παλιότερο αντίγραφο ({age} ημερών)")
            return row[0]["data"]
        raise
    sb("osm_cache?on_conflict=region", "POST", {"region": slug, "fetched_at": dt.datetime.now(dt.timezone.utc).isoformat(), "data": data},
       prefer="resolution=merge-duplicates,return=minimal")
    return data


def candidates(elements):
    out = {}
    for e in elements:
        t = e.get("tags", {})
        name = (t.get("name") or "").strip()
        kind = t.get("office") or "industrial"
        key = name_key(name)
        if len(key) < 3 or kind in EXCLUDE_KINDS or EXCLUDE_NAME.search(plain(name) + " "):
            continue
        website = t.get("website") or t.get("contact:website") or t.get("url") or ""
        website = website.split(";")[0].strip()
        if website and not website.startswith("http"):
            website = "https://" + website
        p = plain(name + " " + t.get("description", ""))
        sector = S_IT if kind == "it" or IT_NAME.search(p) else next((s for rx, s in NAME_SECTOR if rx.search(p)), KIND_SECTOR.get(kind, S_SERVICES))
        row = {"name": name, "key": key, "kind": kind, "sector": sector, "website": website,
               "phone": (t.get("phone") or t.get("contact:phone") or "").split(";")[0].strip(),
               "email": (t.get("email") or t.get("contact:email") or "").split(";")[0].strip(),
               "city": t.get("addr:city") or t.get("addr:suburb") or "",
               "street": (t.get("addr:street", "") + " " + t.get("addr:housenumber", "")).strip(),
               "osm": f"https://www.openstreetmap.org/{e.get('type')}/{e.get('id')}", "text": p + " " + plain(KIND_LABEL.get(kind, kind))}
        prev = out.get(key)
        if not prev or (row["website"] and not prev["website"]):
            out[key] = row
    return list(out.values())


def base_score(r):
    return (-40 if r["sector"] == S_IT else 0) + (25 if r["website"] else 0) + (15 if r["phone"] else 0) + (15 if r["email"] else 0) + (5 if r["kind"] in SMALL_OFFICE else 15)


def enrich(r):
    """Ανοίγει την αρχική σελίδα και, αν υπάρχει, τη σελίδα επικοινωνίας. Ψάχνει email και ένδειξη ότι η εταιρεία έχει προσωπικό."""
    r["site_ok"], r["careers"] = False, False
    if not r["website"]:
        return r
    try:
        html = http(r["website"], timeout=12, limit=400_000).decode("utf-8", "ignore")
        r["site_ok"] = True
        pages = [html]
        m = CONTACT_HREF.search(html)
        if m:
            try:
                pages.append(http(urllib.parse.urljoin(r["website"], m.group(1)), timeout=12, limit=400_000).decode("utf-8", "ignore"))
            except Exception:
                pass
        text = " ".join(pages)
        r["careers"] = bool(CAREERS.search(plain(text[:600_000])))
        if not r["email"]:
            host = urllib.parse.urlparse(r["website"]).hostname or ""
            dom = ".".join(host.split(".")[-2:])
            found = [e for e in dict.fromkeys(EMAIL_RE.findall(text)) if not BAD_EMAIL.search(e)]
            same = [e for e in found if e.lower().endswith(dom)]
            pick = sorted(same or found, key=lambda e: (not re.match(r"(info|contact|hr|office|sales|hello)@", e, re.I), len(e)))
            if pick:
                r["email"], r["email_from_site"] = pick[0], True
    except Exception:
        pass
    return r


def final(r, search):
    score = (25 if r["site_ok"] else 0) + (15 if r["phone"] else 0) + (15 if r["email"] else 0) + (5 if r["kind"] in SMALL_OFFICE else 15) \
        + (15 if r["careers"] else 0) + (15 if r["sector"] != S_SERVICES or r["kind"] in ("insurance", "financial", "consulting", "it", "telecommunication") else 5)
    low = r["sector"] == S_IT
    if low:
        score = min(score, 40)
    label = KIND_LABEL.get(r["kind"], "Εταιρεία")
    reasons = [f"Είδος: {label}", "Η ιστοσελίδα ανοίγει κανονικά" if r["site_ok"] else ("Η ιστοσελίδα δεν άνοιξε στον έλεγχο" if r["website"] else "Δεν βρέθηκε ιστοσελίδα")]
    if r["careers"]:
        reasons.append("Η ιστοσελίδα έχει ενότητα για θέσεις εργασίας ή προσωπικό, ένδειξη ότι απασχολεί ομάδα")
    if low:
        reasons.append("Εταιρεία πληροφορικής: χαμηλή προτεραιότητα για εκπαίδευση Excel και Office")
    if r.get("email_from_site"):
        reasons.append("Το email βρέθηκε στην ιστοσελίδα της εταιρείας")
    notes = []
    if not r["phone"]:
        notes.append("Δεν βρέθηκε τηλέφωνο.")
    if not r["email"]:
        notes.append("Δεν βρέθηκε email.")
    notes.append("Τα στοιχεία προέρχονται από το OpenStreetMap, που το συμπληρώνουν εθελοντές: επιβεβαίωσέ τα πριν από την επαφή. Το μέγεθος της εταιρείας δεν είναι γνωστό.")
    today = dt.datetime.now(ATHENS).date().isoformat()
    return {"name": r["name"][:150], "name_key": r["key"], "sector": r["sector"], "city": ", ".join(x for x in (r["street"], r["city"]) if x)[:120],
            "size": "", "legal_form": label, "website": r["website"][:300], "phone": r["phone"][:60], "email": r["email"][:120], "score": min(100, score),
            "reasons": reasons, "sources": [x for x in (r["website"], r["osm"]) if x], "status": "new", "verified": r["site_ok"], "unverified": " ".join(notes),
            "source": "osm", "region": search.get("region") or "Αττική", "search_id": search["id"], "found_at": today, "events": [{"t": today, "text": "Βρέθηκε από την αναζήτηση: " + search["name"]}]}


def region_of(text):
    p = plain(text or "αττικη")
    for k, v in REGIONS.items():
        if k in p:
            return v
    return None


def matches(r, search):
    if search.get("sectors") and r["sector"] not in search["sectors"]:
        return False
    words = [w for w in re.split(r"[,;\s]+", plain(search.get("keywords") or "")) if len(w) >= 4]
    return not words or any(w[:6] in r["text"] or w[:6] in plain(r["sector"]) for w in words)


def main():
    if not SB_URL or not SB_KEY:
        print("Δεν έχουν οριστεί τα SUPABASE_URL και SUPABASE_SERVICE_KEY. Ο μηχανισμός δεν εκτελείται.")
        return 0
    now = dt.datetime.now(ATHENS)
    settings = (sb("config?key=eq.settings&select=value") or [{"value": {}}])[0]["value"]
    searches = sb("searches?select=*&order=created_at") or []
    auto = settings.get("auto") is not False
    force_weekly = os.environ.get("FORCE_WEEKLY") == "1"

    def due(s):
        if s.get("pending"):
            return True
        if not (s.get("weekly") and auto):
            return False
        last = (s.get("last_run") or "")[:10]
        return force_weekly or (now.weekday() == 0 and last != now.date().isoformat())

    todo = [s for s in searches if due(s)]
    set_status(last_check=now.isoformat(timespec="minutes"), source="OpenStreetMap")
    if not todo:
        print("Καμία αναζήτηση σε αναμονή.")
        return 0
    known = {r["name_key"] for r in sb("prospects?select=name_key") or []}
    crm = (sb("config?key=eq.crm&select=value") or [{"value": {}}])[0]["value"]
    crm_keys = {name_key(n) for n in crm.get("names", [])}

    def already(k):
        return k in known or k in crm_keys or any(len(c) >= 6 and (k.startswith(c) or c.startswith(k)) for c in crm_keys if len(k) >= 6)

    cache, total, failed = {}, 0, False
    status = (sb("config?key=eq.scraper_status&select=value") or [{"value": {}}])[0]["value"]
    for s in todo:
        try:
            reg = region_of(s.get("region"))
            if not reg:
                raise RuntimeError("Η περιοχή δεν υποστηρίζεται ακόμα. Διάλεξε μία από τη λίστα του dashboard.")
            slug, bbox = reg
            if bbox not in cache:
                cache[bbox] = region_candidates(slug, bbox)
            want = max(1, min(40, int(s.get("max_results") or 15)))
            pool = [r for r in cache[bbox] if matches(r, s) and not already(r["key"]) and (r["website"] or r["phone"])]
            pool.sort(key=base_score, reverse=True)
            pool = [dict(r) for r in pool[: want * 3]]
            with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
                pool = list(ex.map(enrich, pool))
            rows = sorted((final(r, s) for r in pool), key=lambda x: x["score"], reverse=True)[:want]
            if rows:
                sb("prospects?on_conflict=name_key", "POST", rows, prefer="resolution=ignore-duplicates,return=minimal")
                known.update(r["name_key"] for r in rows)
            sb(f"searches?id=eq.{s['id']}", "PATCH", {"pending": False, "last_run": now.isoformat(), "last_found": len(rows), "last_error": None}, prefer="return=minimal")
            total += len(rows)
            print(f"{s['name']}: {len(rows)} νέες εταιρείες από {len(pool)} που ελέγχθηκαν")
        except SourceDown as e:
            tries = int(status.get("source_failures") or 0) + 1
            status["source_failures"] = tries
            keep = tries < 4
            msg = str(e) + (" Θα ξαναδοκιμάσει μόνο του σε 15 λεπτά περίπου." if keep else " Απέτυχε 4 φορές στη σειρά. Δοκίμασε ξανά αργότερα.")
            print(f"{s['name']}: {msg}")
            sb(f"searches?id=eq.{s['id']}", "PATCH", {"pending": keep, "last_error": msg}, prefer="return=minimal")
            failed = True
        except Exception as e:
            msg = str(e)[:200]
            print(f"{s['name']}: ΣΦΑΛΜΑ {msg}")
            sb(f"searches?id=eq.{s['id']}", "PATCH", {"pending": False, "last_run": now.isoformat(), "last_found": 0, "last_error": msg}, prefer="return=minimal")
    if failed:
        set_status(source_failures=status.get("source_failures", 1))
    else:
        set_status(last_run=now.isoformat(timespec="minutes"), last_found=total, last_searches=len(todo), source_failures=0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
