#!/usr/bin/env python3
"""Build the Open Labs Atlas (labs.renaissancelabs.eu) from data/regions/*.json plus data/patches/*.json.

Usage: python3 tools/build.py
Writes: data/labs.json, labs.csv, index.html, labs/<slug>/index.html, about/index.html,
        sitemap.xml, robots.txt, llms.txt, CNAME, _headers
Everything user-visible is HTML-escaped; only http(s) URLs are emitted as links.
"""
import csv, glob, hashlib, html, json, math, os, re, sys, datetime, shutil, unicodedata
from urllib.parse import urlparse
from relationships import Relationships
from research_stack import Stack

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
DOMAIN = "labs.renaissancelabs.eu"
SITE = "https://" + DOMAIN
REPO_URL = "https://github.com/RenaissanceLabs-EU/labs-atlas"
SUGGEST_URL = REPO_URL + "/issues/new?template=suggest-lab.yml"
CORRECT_URL = REPO_URL + "/issues/new?template=correct-lab.yml"
def _data_date():
    import collections as _c
    dates = _c.Counter()
    for p in glob.glob(os.path.join(ROOT, "data/openness/*.json")):
        try: dates[json.load(open(p)).get("fetched")] += 1
        except Exception: pass
    return (dates.most_common(1)[0][0] if dates else None) or datetime.date.today().isoformat()


TODAY = os.environ.get("ATLAS_DATE") or _data_date()

TYPES = {
    "startup": "Independent company",
    "nonprofit": "Nonprofit",
    "collective": "Community collective",
    "institute": "Institute",
    "academic": "Academic lab",
    "corporate": "Large company",
}
TYPE_COLOR = {"startup": "#c79a3f", "nonprofit": "#4f7a6a", "collective": "#a35c47", "institute": "#5a6f9a", "academic": "#7d6a9a", "corporate": "#6b6459"}

# explicit friendly URL slugs where the automatic one would be unclear
SLUG_OVERRIDES = {
    "allen-institute-for-ai-ai2": "ai2",
    "allen-institute-for-ai": "ai2",
    "ai2": "ai2",
}

EUROPE = set("""Albania Andorra Austria Belarus Belgium Bulgaria Croatia Cyprus Czechia Denmark Estonia Finland France Germany Greece Hungary Iceland Ireland Italy Kosovo Latvia Liechtenstein Lithuania Luxembourg Malta Moldova Monaco Montenegro Netherlands Norway Poland Portugal Romania Russia Serbia Slovakia Slovenia Spain Sweden Switzerland Turkey Türkiye Ukraine UK Scotland England Wales Georgia Armenia Azerbaijan""".split()) | {"Bosnia and Herzegovina", "Czech Republic", "North Macedonia", "United Kingdom", "Northern Ireland", "Faroe Islands", "San Marino"}
NORTH_AMERICA = {"United States", "USA", "US", "Canada", "Mexico"}
LATAM = {"Argentina", "Bolivia", "Brazil", "Chile", "Colombia", "Costa Rica", "Cuba", "Dominican Republic", "Ecuador", "El Salvador", "Guatemala", "Honduras", "Jamaica", "Nicaragua", "Panama", "Paraguay", "Peru", "Puerto Rico", "Trinidad and Tobago", "Uruguay", "Venezuela", "Haiti", "Barbados", "Bahamas"}
MIDEAST = {"Israel", "United Arab Emirates", "UAE", "Saudi Arabia", "Qatar", "Iran", "Kuwait", "Bahrain", "Oman", "Jordan", "Lebanon", "Iraq", "Syria", "Yemen", "Palestine"}
OCEANIA = {"Australia", "New Zealand", "Fiji", "Papua New Guinea", "Samoa", "Tonga"}
AFRICA = {"Algeria", "Angola", "Benin", "Botswana", "Burkina Faso", "Burundi", "Cameroon", "Cape Verde", "Chad", "Congo", "DR Congo", "Democratic Republic of the Congo", "Egypt", "Ethiopia", "Gabon", "Gambia", "Ghana", "Guinea", "Ivory Coast", "Côte d'Ivoire", "Kenya", "Lesotho", "Liberia", "Libya", "Madagascar", "Malawi", "Mali", "Mauritania", "Mauritius", "Morocco", "Mozambique", "Namibia", "Niger", "Nigeria", "Rwanda", "Senegal", "Sierra Leone", "Somalia", "South Africa", "South Sudan", "Sudan", "Tanzania", "Togo", "Tunisia", "Uganda", "Zambia", "Zimbabwe"}


def region_of(country):
    c = (country or "").strip()
    if c in NORTH_AMERICA: return "North America"
    if c in LATAM: return "Latin America"
    if c in MIDEAST: return "Middle East"
    if c in OCEANIA: return "Oceania"
    if c in AFRICA: return "Africa"
    if c in EUROPE: return "Europe"
    return "Asia" if c else "Other"


def clean_url(u):
    if not u or not isinstance(u, str): return None
    u = u.strip()
    p = urlparse(u)
    if p.scheme not in ("http", "https") or not p.netloc: return None
    return u


def clean_email(e):
    if not e or not isinstance(e, str): return None
    e = e.strip()
    return e if re.fullmatch(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", e) else None


def sort_name_key(name):
    s = unicodedata.normalize("NFKD", str(name or ""))
    ascii_s = "".join(ch for ch in s if not unicodedata.combining(ch)).lower()
    return (ascii_s, str(name or "").lower())


def slug(s):
    s = re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")
    return s or "lab"


def split_name(name):
    """'LAION (incl. OpenAssistant)' -> ('LAION', 'incl. OpenAssistant')."""
    m = re.match(r"^(.*?)\s*\((.+)\)\s*$", name.strip())
    if m and m.group(1):
        return m.group(1).strip(), m.group(2).strip()
    return name.strip(), None


def domain(u):
    try:
        d = urlparse(u).netloc.lower()
        return d[4:] if d.startswith("www.") else d
    except Exception:
        return ""


def num(x):
    try:
        return float(x)
    except Exception:
        return None


def s_or_none(v, n=1200):
    return str(v).strip()[:n] if v not in (None, "", []) else None


def items(r, key, fields, urlfield="url", limit=5, n=400):
    out = []
    for it in (r.get(key) or [])[:limit]:
        if not isinstance(it, dict): continue
        row = {f: s_or_none(it.get(f), n) for f in fields}
        if urlfield in row: row[urlfield] = clean_url(it.get(urlfield))
        if not (row.get("name") or row.get("title")): continue
        out.append(row)
    return out


def load():
    seen_id, seen_dom, labs, skipped = {}, {}, [], []
    patches = {}
    def patch_rank(path):
        n = os.path.basename(path)
        return (9 if n.startswith("zz") else 3 if n.startswith("thin") else 2 if n.startswith("editorial") else 1, n)
    for path in sorted(glob.glob("data/patches/*.json"), key=patch_rank):
        try:
            for pr in json.load(open(path, encoding="utf-8")):
                if isinstance(pr, dict) and pr.get("id"):
                    patches.setdefault(slug(pr["id"]), {}).update(pr)
        except Exception as ex:
            print("!! cannot parse", path, ex, file=sys.stderr)
    all_rows = []
    for path in sorted(glob.glob("data/regions/*.json")):
        if os.path.basename(path).startswith("_"): continue
        try:
            all_rows.extend(json.load(open(path, encoding="utf-8")))
        except Exception as ex:
            print("!! cannot parse", path, ex, file=sys.stderr)
    for r in all_rows:
        if not isinstance(r, dict) or not r.get("name"):
            continue
        orig_id = slug(r.get("id") or r["name"])
        pt = patches.get(orig_id)
        if pt:
            if pt.get("_remove"):
                skipped.append((r["name"], "removed by patch")); continue
            r = {**r, **{k: v for k, v in pt.items() if k not in ("id", "_remove")}}
        lat, lon = num(r.get("lat")), num(r.get("lon"))
        if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            skipped.append((r.get("name"), "bad coordinates")); continue
        site = clean_url(r.get("website"))
        dom = domain(site) if site else ""
        if orig_id in seen_id:
            skipped.append((r["name"], "duplicate id " + orig_id)); continue
        if dom and dom in seen_dom and dom not in ("github.com", "huggingface.co"):
            skipped.append((r["name"], "duplicate website with " + seen_dom[dom])); continue
        t = r.get("type") if r.get("type") in TYPES else "startup"
        focus = [str(f).strip() for f in (r.get("focus") or []) if str(f).strip()][:6]
        rel = []
        for n in (r.get("notable_releases") or [])[:4]:
            if isinstance(n, dict) and n.get("name"):
                rel.append({"name": str(n["name"])[:120], "url": clean_url(n.get("url")), "note": str(n.get("note") or "")[:300]})
        people = []
        for p in (r.get("key_people") or []):
            if isinstance(p, dict) and p.get("name"):
                people.append({"name": str(p["name"]).strip()[:80], "role": s_or_none(p.get("role"), 120),
                               "url": clean_url(p.get("url")), "note": s_or_none(p.get("note"), 240)})
        people = [p for p in people if len(p["name"].split()) >= 2]
        if not people:
            people = [{"name": str(n).strip()[:80], "role": None, "url": None, "note": None} for n in (r.get("people_public") or []) if len(str(n).split()) >= 2]
        disp, alias = split_name(str(r["name"]))
        about_raw = r.get("about") if isinstance(r.get("about"), list) else [r.get("about")]
        lab = {
            "orig_id": orig_id, "name": disp, "alias": alias, "full_name": str(r["name"]).strip(), "type": t,
            "founded": r.get("founded") if isinstance(r.get("founded"), int) else None,
            "country": str(r.get("country") or "").strip(), "city": str(r.get("city") or "").strip(),
            "lat": round(lat, 4), "lon": round(lon, 4),
            "website": site, "huggingface": clean_url(r.get("huggingface")), "github": clean_url(r.get("github")),
            "x": clean_url(r.get("x")), "discord": clean_url(r.get("discord")), "linkedin": clean_url(r.get("linkedin")),
            "contact_email": clean_email(r.get("contact_email")),
            "summary": str(r.get("summary") or "").strip(),
            "tagline": s_or_none(r.get("tagline"), 220),
            "about": [str(x).strip() for x in about_raw if x and str(x).strip()][:4],
            "mission": s_or_none(r.get("mission"), 900),
            "notice": s_or_none(r.get("notice"), 420),
            "known_for": [str(x).strip()[:160] for x in (r.get("known_for") or []) if str(x).strip()][:5],
            "focus": focus,
            "contributions": items(r, "contributions", ["title", "note", "year"], urlfield="_", limit=6, n=360),
            "github_highlights": items(r, "github_highlights", ["name", "url", "note"], limit=4, n=240),
            "hf_highlights": items(r, "hf_highlights", ["name", "url", "kind", "note"], limit=4, n=240),
            "papers": items(r, "papers", ["title", "url", "year"], limit=4, n=240),
            "notable_releases": rel,
            "openness": str(r.get("openness") or "").strip(),
            "key_people": people[:8],
            "discord_note": s_or_none(r.get("discord_note"), 240),
            "contact_note": s_or_none(r.get("contact_note"), 240),
            "sources": [u for u in (clean_url(s) for s in (r.get("sources") or [])) if u][:8],
            "related_labs": [slug(x) for x in (r.get("related_labs") or []) if isinstance(x, str) and x.strip()][:8],
            "featured": bool(r.get("featured")),
            "showcase_title": s_or_none(r.get("showcase_title"), 80),
            "showcase": [
                {
                    "name": s_or_none(it.get("name"), 80),
                    "url": clean_url(it.get("url")),
                    "image": it.get("image") if isinstance(it.get("image"), str) and it.get("image").startswith("/assets/") else None,
                    "badge": s_or_none(it.get("badge"), 40),
                    "domain": s_or_none(it.get("domain"), 60),
                    "note": s_or_none(it.get("note"), 240),
                }
                for it in (r.get("showcase") or [])[:6]
                if isinstance(it, dict) and it.get("name") and clean_url(it.get("url"))
            ],
            "confidence": r.get("confidence") if r.get("confidence") in ("high", "medium") else "medium",
        }
        lab["region"] = region_of(lab["country"])
        if not lab["summary"]:
            skipped.append((lab["name"], "no summary")); continue
        seen_id[orig_id] = True
        if dom: seen_dom[dom] = orig_id
        labs.append(lab)
    # friendly, unique URL slugs
    used = set()
    for l in sorted(labs, key=lambda x: x["name"].lower()):
        base = SLUG_OVERRIDES.get(l["orig_id"]) or slug(l["name"])
        s, i = base, 2
        while s in used:
            s = f"{base}-{i}"; i += 1
        used.add(s)
        l["id"] = s
    labs.sort(key=lambda l: sort_name_key(l["name"]))
    return labs, skipped


PEOPLE = {}        # id -> person record (public fields only)
LAB_NAMES_BY_ID = {}
PEOPLE_BY_NAME = {}  # normalised real name -> id


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def load_people(labs):
    lab_ids = {l["id"] for l in labs}
    name2id = {}
    for l in labs:
        name2id[norm(l["name"])] = l["id"]
        if l.get("alias"): name2id.setdefault(norm(l["alias"]), l["id"])
    PEOPLE.clear(); PEOPLE_BY_NAME.clear()
    for path in sorted(glob.glob("data/people/*.json")):
        try:
            r = json.load(open(path, encoding="utf-8"))
        except Exception as ex:
            print("!! cannot parse", path, ex, file=sys.stderr); continue
        pid = slug(r.get("id") or os.path.basename(path)[:-5])
        display = s_or_none(r.get("display") or r.get("name"), 80)
        if not display or not r.get("bio"): continue
        h = r.get("handles") or {}
        handles = {k: s_or_none(h.get(k), 200) for k in ("github", "huggingface", "x", "openalex", "orcid")}
        for k in ("scholar", "website", "linkedin"):
            handles[k] = clean_url(h.get(k))
        aff = []
        for a in (r.get("affiliations") or []):
            if isinstance(a, dict) and (a.get("org") or a.get("lab")):
                lab = a.get("lab") if a.get("lab") in lab_ids else None
                if lab is None and a.get("org"):
                    org_n = norm(re.sub(r"\(.*?\)", "", a["org"]))
                    lab = name2id.get(org_n)
                aff.append({"lab": lab, "org": s_or_none(a.get("org"), 120), "role": s_or_none(a.get("role"), 160),
                            "current": bool(a.get("current", True)), "since": a.get("since") if isinstance(a.get("since"), int) else None})
        act = {}
        ap = f"data/activity/{pid}.json"
        if os.path.exists(ap):
            try: act = json.load(open(ap, encoding="utf-8"))
            except Exception: act = {}
            used = act.get("handles")
            if used is not None and any((used.get(k) or "").lower() != (handles.get(k) or "").lower() for k in ("github", "huggingface", "openalex")):
                act = {}  # handles changed since the data was fetched: do not show another account's activity
        p = {"id": pid, "name": s_or_none(r.get("name"), 80), "display": display, "kind": "handle" if r.get("kind") == "handle" else "person",
             "founder": bool(r.get("founder")), "cv": clean_url(r.get("cv")), "quote": s_or_none(r.get("quote"), 300),
             "journey": [j for j in (r.get("journey") or []) if isinstance(j, dict) and j.get("title")][:20],
             "publications": [pub for pub in (r.get("publications") or []) if isinstance(pub, dict) and pub.get("title")][:20],
             "films": [fm for fm in (r.get("films") or []) if isinstance(fm, dict) and fm.get("id") and fm.get("title")][:8],
             "handles": handles, "affiliations": aff, "independent": bool(r.get("independent")), "fame_basis": s_or_none(r.get("fame_basis"), 300),
             "bio": str(r["bio"]).strip()[:900], "known_for": [str(x).strip()[:140] for x in (r.get("known_for") or []) if str(x).strip()][:5],
             "sources": [u for u in (clean_url(s) for s in (r.get("bio_sources") or [])) if u][:8], "activity": act,
             "avatar": os.path.exists(f"assets/people/{pid}.png"), "contributor": bool(r.get("contributor")), "auto": bool(r.get("auto")), "enriched": bool(r.get("enriched"))}
        PEOPLE[pid] = p
        if p["name"]: PEOPLE_BY_NAME[norm(p["name"])] = pid
    return PEOPLE


PERMISSIVE = {"apache-2.0", "mit", "bsd-2-clause", "bsd-3-clause", "bsd", "isc", "cc-by-4.0", "cc-by-3.0", "cc-by-2.0", "cc0-1.0", "unlicense", "zlib", "bsl-1.0", "afl-3.0", "artistic-2.0", "openmdw-1.1", "wtfpl", "ofl-1.1", "odc-by", "pddl", "cdla-permissive-2.0", "cdla-permissive-1.0"}
COPYLEFT = {"gpl-2.0", "gpl-3.0", "gpl", "agpl-3.0", "lgpl-2.1", "lgpl-3.0", "lgpl", "mpl-2.0", "epl-2.0", "cc-by-sa-4.0", "cc-by-sa-3.0", "odbl", "cdla-sharing-1.0"}
PRETTY = {"apache-2.0": "Apache-2.0", "mit": "MIT", "bsd-2-clause": "BSD-2-Clause", "bsd-3-clause": "BSD-3-Clause", "bsd": "BSD", "isc": "ISC",
          "cc-by-4.0": "CC BY 4.0", "cc-by-3.0": "CC BY 3.0", "cc-by-sa-4.0": "CC BY-SA 4.0", "cc-by-nc-4.0": "CC BY-NC 4.0", "cc-by-nc-sa-4.0": "CC BY-NC-SA 4.0",
          "cc-by-nc-nd-4.0": "CC BY-NC-ND 4.0", "cc0-1.0": "CC0 1.0", "agpl-3.0": "AGPL-3.0", "gpl-3.0": "GPL-3.0", "gpl-2.0": "GPL-2.0", "lgpl-3.0": "LGPL-3.0",
          "mpl-2.0": "MPL-2.0", "unlicense": "Unlicense", "openrail": "OpenRAIL", "openrail++": "OpenRAIL++", "creativeml-openrail-m": "CreativeML OpenRAIL-M",
          "bigscience-openrail-m": "BigScience OpenRAIL-M", "llama2": "Llama 2", "llama3": "Llama 3", "llama3.1": "Llama 3.1", "llama3.2": "Llama 3.2", "llama3.3": "Llama 3.3",
          "llama4": "Llama 4", "gemma": "Gemma terms", "openmdw-1.1": "OpenMDW-1.1", "other": "Custom licence", "noassertion": "Custom licence", "none": "Not stated",
          "odc-by": "ODC-By", "odbl": "ODbL", "ofl-1.1": "OFL-1.1", "afl-3.0": "AFL-3.0", "artistic-2.0": "Artistic-2.0"}


def lic_key(k):
    k = (k or "none").lower()
    return "other" if k == "noassertion" else k


def lic_class(k):
    k = lic_key(k)
    if k in PERMISSIVE: return "permissive"
    if k in COPYLEFT: return "copyleft"
    if k == "none": return "unstated"
    return "restricted"


def lic_name(k):
    k = lic_key(k)
    if k in PRETTY: return PRETTY[k]
    m = re.match(r"^cc-([a-z-]+?)-(\d(?:\.\d)?)$", k)
    if m: return f"CC {m.group(1).upper()} {m.group(2)}"
    return k.upper() if re.fullmatch(r"[a-z0-9.+\-]+", k) and len(k) <= 14 else k


def lic_status(counts):
    total = sum((counts or {}).values())
    if not total: return None
    op = sum(v for k, v in counts.items() if lic_class(k) in ("permissive", "copyleft"))
    rs = sum(v for k, v in counts.items() if lic_class(k) == "restricted")
    share = op / total
    if share >= 0.7: return "open"
    if share >= 0.3: return "mixed"
    return "restricted" if rs >= total * 0.3 else "unstated"


def lic_chips(counts):
    out = {}
    for k, v in (counts or {}).items():
        out[lic_key(k)] = out.get(lic_key(k), 0) + v
    return [{"name": lic_name(k), "count": v, "cls": lic_class(k)} for k, v in sorted(out.items(), key=lambda kv: -kv[1])][:6]


def days_since(iso):
    try:
        d = datetime.datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return (datetime.datetime.now(datetime.timezone.utc) - d).days
    except Exception:
        return None


def ago(days):
    if days is None: return "unknown"
    if days <= 0: return "today"
    if days == 1: return "yesterday"
    if days < 30: return f"{days} days ago"
    if days < 60: return "1 month ago"
    if days < 365: return f"{days // 30} months ago"
    y = days // 365
    return f"{y} year{'s' if y > 1 else ''} ago"


def fmt_count(n):
    if n is None: return "0"
    n = int(n)
    if n >= 1_000_000_000: return f"{n / 1_000_000_000:.1f}B"
    if n >= 1_000_000: return f"{n / 1_000_000:.1f}M"
    if n >= 10_000: return f"{n / 1_000:.1f}k"
    return f"{n:,}"


def lab_openness(lid):
    """Licence status, freshness, and HF metrics from data/openness/<id>.json (fetched by tools/fetch_openness.py)."""
    p = f"data/openness/{lid}.json"
    if not os.path.exists(p): return None, None, None
    try: d = json.load(open(p, encoding="utf-8"))
    except Exception: return None, None, None
    g, h = d.get("github") or {}, d.get("hf") or {}
    lic = {}
    if h.get("models"):
        lic["weights"] = {"status": lic_status(h.get("model_licenses")), "chips": lic_chips(h.get("model_licenses")), "n": h.get("models"), "sample": sum((h.get("model_licenses") or {}).values())}
    if g.get("repos"):
        lic["code"] = {"status": lic_status(g.get("licenses")), "chips": lic_chips(g.get("licenses")), "n": g.get("repos"), "sample": sum((g.get("licenses") or {}).values())}
    if h.get("datasets"):
        lic["data"] = {"status": lic_status(h.get("dataset_licenses")), "chips": lic_chips(h.get("dataset_licenses")), "n": h.get("datasets"), "sample": sum((h.get("dataset_licenses") or {}).values())}
    lic["as_of"] = d.get("fetched")
    acts = [x for x in (g.get("last_push"), h.get("last_modified"), (h.get("latest_model") or {}).get("created"), (h.get("latest_dataset") or {}).get("created")) if x]
    fresh = None
    if acts:
        last = max(acts)
        days = days_since(last)
        rel = [x for x in ((h.get("latest_model") or {}), (h.get("latest_dataset") or {})) if x.get("created")]
        for x in rel: x["kind"] = "model" if "/datasets/" not in x["url"] else "dataset"
        latest = max(rel, key=lambda x: x["created"]) if rel else None
        fresh = {"last_activity": last[:10], "days": days, "status": "active" if (days is not None and days <= 90) else "quiet" if (days is not None and days <= 365) else "dormant",
                 "latest": ({"name": latest["name"], "url": latest["url"], "date": latest["created"][:10], "kind": latest["kind"], "days": days_since(latest["created"])} if latest else None),
                 "recent_repos_90d": g.get("recent_repos_90d"), "latest_repo": g.get("latest_repo")}
    hf_stats = None
    if h.get("org") and (h.get("models") or h.get("datasets") or h.get("spaces") or h.get("total_downloads_30d") is not None):
        hf_stats = {
            "org": h.get("org"),
            "as_of": d.get("fetched"),
            "models": int(h.get("models") or 0),
            "datasets": int(h.get("datasets") or 0),
            "spaces": int(h.get("spaces") or 0),
            "followers": h.get("followers") if isinstance(h.get("followers"), int) else None,
            "model_downloads_30d": h.get("model_downloads_30d"),
            "model_downloads_all_time": h.get("model_downloads_all_time"),
            "model_likes": h.get("model_likes"),
            "models_sampled": h.get("models_sampled"),
            "dataset_downloads_30d": h.get("dataset_downloads_30d"),
            "dataset_downloads_all_time": h.get("dataset_downloads_all_time"),
            "dataset_likes": h.get("dataset_likes"),
            "datasets_sampled": h.get("datasets_sampled"),
            "total_downloads_30d": h.get("total_downloads_30d"),
            "total_downloads_all_time": h.get("total_downloads_all_time"),
            "total_likes": h.get("total_likes"),
            "top_models": h.get("top_models") or [],
            "top_datasets": h.get("top_datasets") or [],
        }
    return lic, fresh, hf_stats


def esc(s):
    return html.escape(str(s if s is not None else ""), quote=True)


def hav(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a["lat"], a["lon"], b["lat"], b["lon"]))
    d = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(d))


# ---------- icons (simple stroke glyphs, currentColor) ----------
ICONS = {
    "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3.2 3 14.8 0 18M12 3c-3 3.2-3 14.8 0 18"/>',
    "github": '<circle cx="6" cy="6" r="2.2"/><circle cx="6" cy="18" r="2.2"/><circle cx="18" cy="8" r="2.2"/><path d="M6 8.2v7.6M18 10.2c0 4-6 3-12 6"/>',
    "hf": '<circle cx="12" cy="12" r="9"/><path d="M8.5 14.5c1 1.8 5 1.8 7 0M9 9.5h.01M15 9.5h.01"/>',
    "paper": '<path d="M7 3h8l4 4v14H7z"/><path d="M15 3v4h4M10 12h6M10 16h6"/>',
    "discord": '<path d="M5 6.5C7 5 9 4.5 9 4.5l.6 1.2a10 10 0 0 1 4.8 0L15 4.5s2 .5 4 2c1.4 3.5 1.8 7 1.5 10.5-1.4 1.4-3.2 2-3.2 2l-1-1.7M5 6.5C3.6 10 3.2 13.5 3.5 17c1.4 1.4 3.2 2 3.2 2l1-1.7"/><circle cx="9.2" cy="12" r="1.2"/><circle cx="14.8" cy="12" r="1.2"/>',
    "x": '<path d="M5 5l14 14M19 5L5 19"/>',
    "linkedin": '<rect x="4" y="4" width="16" height="16" rx="2.5"/><path d="M8.5 11v5M8.5 8.2v.01M12 16v-5M12 13c0-2 4-2.6 4 0v3"/>',
    "mail": '<rect x="3.5" y="5.5" width="17" height="13" rx="2"/><path d="M4 7l8 6 8-6"/>',
    "arrow": '<path d="M7 17L17 7M9 7h8v8"/>',
    "pin": '<path d="M12 21s7-6 7-11a7 7 0 0 0-14 0c0 5 7 11 7 11z"/><circle cx="12" cy="10" r="2.5"/>',
}


def icon(name, size=20):
    return f'<svg class="ic" width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{ICONS[name]}</svg>'


def monogram(name):
    parts = re.findall(r"[A-Za-z0-9]+", name)
    if not parts: return "?"
    if len(parts) == 1: return parts[0][:2].upper()
    return (parts[0][0] + parts[1][0]).upper()


def logo_html(l, cls="logo"):
    f = f"assets/logos/{l['id']}.png"
    if os.path.exists(f):
        return f'<span class="{cls}"><img src="/{f}" alt="" width="96" height="96" loading="lazy"></span>'
    hue = sum(ord(c) for c in l["name"]) % 40 + 28
    return f'<span class="{cls} mono" style="--h:{hue}" aria-hidden="true">{esc(monogram(l["name"]))}</span>'


def asset_ver(relpath):
    try:
        return hashlib.sha1(open(os.path.join(ROOT, relpath), "rb").read()).hexdigest()[:8]
    except Exception:
        return "1"


CSS_VER = asset_ver("styles.css")
JS_VER = asset_ver("app.js")
DATA_VER = asset_ver("data/labs.json")


def head(title, desc, path, extra="", image_id="home", image_alt=None, body_class=""):
    url = SITE + path
    img = f"{SITE}/assets/og/{image_id}.jpg"
    alt = image_alt or "Open Labs Atlas: a world map of independent AI labs committed to open source"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{esc(url)}">
<meta property="og:site_name" content="Open Labs Atlas by Renaissance Labs">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:type" content="website">
<meta property="og:url" content="{esc(url)}">
<meta property="og:locale" content="en_GB">
<meta property="og:image" content="{esc(img)}">
<meta property="og:image:type" content="image/jpeg">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{esc(alt)}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{esc(title)}">
<meta name="twitter:description" content="{esc(desc)}">
<meta name="twitter:image" content="{esc(img)}">
<meta name="twitter:image:alt" content="{esc(alt)}">
<meta name="theme-color" content="#fdfaf3">
<link rel="icon" href="/assets/favicon.png">
<link rel="preload" href="/assets/fonts/fraunces-latin-opsz-normal.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="/styles.css?v={CSS_VER}">
{extra}</head>
<body{(' class="' + body_class + '"') if body_class else ""}>
<a class="skip" href="#main">Skip to content</a>
<header class="bar">
  <a class="brand" href="https://renaissancelabs.eu/" aria-label="Renaissance Labs"><img src="/assets/mark.png" alt="" width="28" height="28"><span>Renaissance Labs</span></a>
  <nav aria-label="Main">
    <a href="/">Atlas</a>
    <a href="/map/">Full map</a>
    <a href="/stack/"{' aria-current="page"' if path == '/stack/' else ''}>Stack</a>
    <a href="/impact/">Impact</a>
    <a href="/people/">People</a>
    <a href="/community/">Community</a>
    <a href="/about/">About</a>
    <a href="https://renaissancelabs.eu/">Main site</a>
  </nav>
</header>
"""


def scripts():
    return f"""<script src="/assets/vendor/d3.min.js"></script>
<script src="/assets/vendor/topojson-client.min.js"></script>
<script src="/app.js?v={JS_VER}" data-labs-v="{DATA_VER}" defer></script>
</body>
</html>
"""


def foot():
    return f"""<footer class="foot wrap">
  <p class="brand"><img src="/assets/mark.png" alt="" width="22" height="22"> Renaissance Labs · Open Labs Atlas · Made in Europe</p>
  <p class="foot-links"><a href="/privacy/">Privacy policy</a><a href="/labs.csv">Download data (CSV)</a><a href="{SUGGEST_URL}" target="_blank" rel="noopener">Suggest a lab</a><a href="https://discord.gg/6JUezWZbAm" target="_blank" rel="noopener">Discord</a><a href="https://huggingface.co/RenaissanceLabsEU" target="_blank" rel="noopener">Hugging Face</a><a href="{REPO_URL}" target="_blank" rel="noopener">GitHub</a></p>
</footer>
<script src="/assets/vendor/d3.min.js"></script>
<script src="/assets/vendor/topojson-client.min.js"></script>
<script src="/app.js?v={JS_VER}" data-labs-v="{DATA_VER}" defer></script>
</body>
</html>
"""


def ext(url, inner, cls=""):
    return f'<a class="{cls}" href="{esc(url)}" target="_blank" rel="noopener">{inner}</a>'


def short(u):
    p = urlparse(u)
    return (domain(u) + p.path.rstrip("/"))[:60]


REUSE_CSS = f'<link rel="stylesheet" href="/assets/connections.css?v={asset_ver("assets/connections.css")}">'


def lab_page(l, labs, relationships, stack):
    loc = ", ".join(x for x in (l["city"], l["country"]) if x)
    near = sorted((o for o in labs if o["id"] != l["id"]), key=lambda o: hav(l, o))[:4]
    tagline = l["tagline"] or l["summary"]
    about = l["about"] or ([l["summary"]] if l["tagline"] else [])

    acts = []
    if l["website"]: acts.append(ext(l["website"], f'Visit website {icon("arrow", 16)}', "btn"))
    for key, label, ic in (("github", "GitHub", "github"), ("huggingface", "Hugging Face", "hf"), ("discord", "Discord", "discord")):
        if l[key]: acts.append(ext(l[key], f'{icon(ic, 16)} {label}', "btn ghost"))
    tags = "".join(f'<span class="tag">{esc(f)}</span>' for f in l["focus"])

    stats = []
    if l["founded"]: stats.append(("Founded", str(l["founded"])))
    stats.append(("Type", TYPES[l["type"]]))
    stats.append(("Based in", loc or l["region"]))
    if l.get("fresh"): stats.append(("Last activity", ago(l["fresh"]["days"]).capitalize(), l["fresh"]["last_activity"]))
    hfs = l.get("hf_stats")
    if hfs and (hfs.get("total_downloads_30d") or 0) > 0:
        stats.append(("HF downloads (30d)", fmt_count(hfs["total_downloads_30d"])))
    if l["papers"]: stats.append(("Key papers", str(len(l["papers"]))))
    feat = len(l["github_highlights"]) + len(l["hf_highlights"])
    if feat: stats.append(("Featured projects", str(feat)))
    stats_html = "".join(f'<div><dt>{esc(s[0])}</dt><dd' + (f' data-ago="{esc(s[2])}" data-cap="1"' if len(s) > 2 else "") + f'>{esc(s[1])}</dd></div>' for s in stats)

    sections, toc = [], []

    def add(id_, title, body):
        toc.append((id_, title))
        sections.append(f'<section class="blk" id="{id_}"><h2>{esc(title)}</h2>{body}</section>')

    if about or l["mission"]:
        body = "".join(f"<p>{esc(p)}</p>" for p in about)
        if l["mission"]:
            body += f'<blockquote class="mission"><span class="eyebrow">Mission and ambitions</span><p>{esc(l["mission"])}</p></blockquote>'
        add("about", "About", f'<div class="prose-lg">{body}</div>')

    if l["showcase"]:
        scards = ""
        for sc in l["showcase"]:
            img_html = (f'<div class="scard-media"><img src="{esc(sc["image"])}" alt="{esc(sc["name"])} preview" width="1280" height="800" loading="lazy">'
                        + (f'<span class="scard-badge">{esc(sc["badge"])}</span>' if sc.get("badge") else "")
                        + '</div>') if sc.get("image") else ""
            dom_html = f'<span class="scard-dom">{esc(sc["domain"] or short(sc["url"]))}</span>'
            note_html = f'<p>{esc(sc["note"])}</p>' if sc.get("note") else ""
            scards += ext(sc["url"], f'{img_html}<div class="scard-body">{dom_html}<h3>{esc(sc["name"])}</h3>{note_html}<span class="scard-cta">Explore {icon("arrow", 14)}</span></div>', "scard")
        add("platforms", l["showcase_title"] or "Featured platforms", f'<div class="showcase-grid">{scards}</div>')

    if l["known_for"]:
        add("known-for", "Known for", '<ol class="famous">' + "".join(f'<li><span class="n">{i:02d}</span><p>{esc(k)}</p></li>' for i, k in enumerate(l["known_for"], 1)) + "</ol>")

    if l["contributions"]:
        lis = ""
        for c in l["contributions"]:
            yr = f'<span class="yr">{esc(c["year"])}</span>' if c.get("year") else '<span class="yr dot"></span>'
            lis += f'<li>{yr}<div><h3>{esc(c["title"])}</h3>' + (f'<p>{esc(c["note"])}</p>' if c.get("note") else "") + "</div></li>"
        cls = "timeline" if any(c.get("year") for c in l["contributions"]) else "timeline noyear"
        add("milestones", "Milestones", f'<ol class="{cls}">{lis}</ol>')

    def panel(kind_cls, ic, title, hub, rows, kinds=False):
        if not rows and not hub: return ""
        if hub:
            head_ = ext(hub, f'{icon(ic, 22)}<span><b>{esc(title)}</b><small>{esc(short(hub))}</small></span>{icon("arrow", 16)}', "panel-head")
        else:
            head_ = f'<div class="panel-head">{icon(ic, 22)}<span><b>{esc(title)}</b></span></div>'
        lis = ""
        for r in rows:
            nm = r.get("name") or ""
            lead = ext(r["url"], esc(nm), "row-name") if r.get("url") else f'<span class="row-name">{esc(nm)}</span>'
            kind = f'<span class="kind">{esc(r["kind"])}</span>' if kinds and r.get("kind") else ""
            lis += f'<li><div class="row-top">{lead}{kind}</div>' + (f'<p>{esc(r["note"])}</p>' if r.get("note") else "") + "</li>"
        return f'<div class="panel {kind_cls}">{head_}<ul>{lis}</ul></div>'

    gh = panel("gh", "github", "GitHub", l["github"], l["github_highlights"])
    hf = panel("hf", "hf", "Hugging Face", l["huggingface"], l["hf_highlights"], kinds=True)
    fr = fresh_section(l)
    if fr: add("activity", "Recent activity", fr)
    hfm = hf_metrics_section(l)
    if hfm: add("hf-metrics", "Hugging Face metrics", hfm)
    if gh or hf:
        add("open-source", "Open source", f'<div class="panels">{gh}{hf}</div>')

    if l["papers"]:
        lis = ""
        for p in l["papers"]:
            t = ext(p["url"], esc(p["title"]), "paper-title") if p.get("url") else f'<span class="paper-title">{esc(p["title"])}</span>'
            lis += f'<li>{icon("paper", 22)}<div>{t}<small>{esc(p["year"]) if p.get("year") else ""}</small></div></li>'
        add("research", "Research papers", f'<ul class="papers">{lis}</ul>')

    if l["notable_releases"]:
        cards = ""
        for n in l["notable_releases"]:
            inner = f'<b>{esc(n["name"])}</b>' + (f'<span>{esc(n["note"])}</span>' if n["note"] else "")
            cards += ext(n["url"], inner + icon("arrow", 16), "release") if n["url"] else f'<div class="release">{inner}</div>'
        add("releases", "Notable releases", f'<div class="releases">{cards}</div>')

    osec = open_section(l)
    if osec: add("openness", "Openness and licences", osec)

    if l["key_people"] or any(a["lab"] == l["id"] and a["current"] for pr in PEOPLE.values() for a in pr["affiliations"]):
        with_profile, without = [], []

        def profile_card(pr, role, note=None):
            av_img = f'<img src="/assets/people/{esc(pr["id"])}.png" alt="" width="48" height="48" loading="lazy">' if pr["avatar"] else esc(monogram(pr["display"]))
            av = f'<a class="avatar prof" href="/people/{esc(pr["id"])}/" tabindex="-1" aria-hidden="true">{av_img}</a>'
            others = [x for x in pr["affiliations"] if x["lab"] and x["lab"] != l["id"] and x["current"] and x["lab"] in LAB_NAMES_BY_ID]
            also = '<small class="also">Also at ' + ", ".join(f'<a href="/labs/{esc(x["lab"])}/">{esc(LAB_NAMES_BY_ID[x["lab"]])}</a>' for x in others[:2]) + "</small>" if others else ""
            return (f'<li class="has-profile">{av}<div><a class="pname" href="/people/{esc(pr["id"])}/">{esc(pr["display"])}</a><span class="ptag">Profile</span>'
                    + (f'<small>{esc(role)}</small>' if role else "") + (f'<p>{esc(note)}</p>' if note else "") + also + spark_svg(pr, "pspark") + "</div></li>")

        for p in l["key_people"]:
            pid = PEOPLE_BY_NAME.get(norm(p["name"]))
            if pid:
                with_profile.append(profile_card(PEOPLE[pid], p.get("role"), p.get("note")))
            else:
                av = f'<span class="avatar" aria-hidden="true">{esc(monogram(p["name"]))}</span>'
                nm = ext(p["url"], esc(p["name"]) + " " + icon("arrow", 13), "pname ext") if p.get("url") else f'<span class="pname">{esc(p["name"])}</span>'
                role = f'<small>{esc(p["role"])}</small>' if p.get("role") else ""
                note = f'<p>{esc(p["note"])}</p>' if p.get("note") else ""
                without.append(f'<li class="no-profile">{av}<div>{nm}{role}{note}</div></li>')
        seen = {norm(p["name"]) for p in l["key_people"]}
        for pr in sorted(PEOPLE.values(), key=lambda x: (1 if x.get("contributor") else 0, x["display"].lower())):
            if any(a["lab"] == l["id"] and a["current"] for a in pr["affiliations"]) and norm(pr["name"] or "") not in seen:
                a = next(a for a in pr["affiliations"] if a["lab"] == l["id"] and a["current"])
                with_profile.append(profile_card(pr, a.get("role")))
        add("people", "People", f'<ul class="people-grid">{"".join(with_profile)}{"".join(without)}</ul><p class="fine">Cards with a gold ring and a Profile tag have a full page with public activity. Listed from the lab\'s own pages and public profiles.</p>')

    tiles = []

    def tile(ic, label, val, url):
        tiles.append(ext(url, f'{icon(ic, 22)}<span><b>{esc(label)}</b><small>{esc(val)}</small></span>{icon("arrow", 16)}', "tile"))
    if l["website"]: tile("globe", "Website", short(l["website"]), l["website"])
    if l["contact_email"]: tile("mail", "Email", l["contact_email"], "mailto:" + l["contact_email"])
    if l["discord"]: tile("discord", "Discord", short(l["discord"]), l["discord"])
    if l["github"]: tile("github", "GitHub", short(l["github"]), l["github"])
    if l["huggingface"]: tile("hf", "Hugging Face", short(l["huggingface"]), l["huggingface"])
    if l["x"]: tile("x", "X", short(l["x"]), l["x"])
    if l["linkedin"]: tile("linkedin", "LinkedIn", short(l["linkedin"]), l["linkedin"])
    notes = "".join(f"<p>{esc(n)}</p>" for n in (l["contact_note"], l["discord_note"]) if n)
    if tiles:
        add("contact", "Contact and community", f'<div class="notes">{notes}</div><div class="tiles">{"".join(tiles)}</div>')

    rel_labs = [o for o in labs if o["id"] in (l.get("related_labs") or []) and o["id"] != l["id"]]
    if rel_labs:
        rel_cards = "".join(
            f'<a class="nb" href="/labs/{esc(o["id"])}/">{logo_html(o, "logo sm")}<span><b>{esc(o["name"])}</b><small>{esc(TYPES[o["type"]])} · {esc(o["city"])}, {esc(o["country"])}</small></span></a>'
            for o in rel_labs)
        add("consortia", "Part of", f'<div class="nb-grid">{rel_cards}</div>')

    srcs = "".join(ext(s, esc(s)) for s in l["sources"])
    add("sources", "Sources", f'<div class="srcs">{srcs}</div><p class="fine">Compiled from the lab\'s public pages, Hugging Face and GitHub. Last checked {TODAY}. Something wrong or out of date? <a href="{CORRECT_URL}" target="_blank" rel="noopener">Open a GitHub issue</a> or tell us on <a href="https://discord.gg/6JUezWZbAm" target="_blank" rel="noopener">Discord</a>.</p>')

    technologies = stack.profile(l["id"])
    if technologies:
        toc.append(("stack", "Research stack"))
    reuse = relationships.profile(l["id"], logo_html)
    if reuse:
        toc.append(("relationships", "Research connections"))
    toc_html = "".join(f'<a href="#{i}">{esc(t)}</a>' for i, t in toc)
    nearby = "".join(f'<a class="nb" href="/labs/{esc(o["id"])}/">{logo_html(o, "logo sm")}<span><b>{esc(o["name"])}</b><small>{esc(o["city"])}, {esc(o["country"])} · {int(hav(l, o)):,} km away</small></span></a>' for o in near)

    ld = {"@context": "https://schema.org", "@type": "Organization", "name": l["name"], "url": l["website"], "description": l["summary"],
          "address": {"@type": "PostalAddress", "addressLocality": l["city"], "addressCountry": l["country"]},
          "sameAs": [u for u in (l["huggingface"], l["github"], l["x"], l["linkedin"]) if u]}
    if l["founded"]: ld["foundingDate"] = str(l["founded"])
    extra = '<script type="application/ld+json">' + json.dumps(ld, ensure_ascii=False).replace("<", "\\u003c") + "</script>\n"
    if reuse or technologies: extra += REUSE_CSS
    alias = f'<span class="alias">{esc(l["alias"])}</span>' if l["alias"] else ""
    notice_html = f'<div class="wrap"><p class="notice"><b>Update</b> {esc(l["notice"])}</p></div>' if l["notice"] else ""

    feat_pill = '<span class="feat-pill">★ Featured Lab</span>' if l.get("featured") else ""
    hero_cls = "lab-hero featured" if l.get("featured") else "lab-hero"
    social_img = l["id"] if os.path.exists(f"assets/og/{l['id']}.jpg") else "home"
    return head(f"{l['name']} · Open Labs Atlas", (tagline or "")[:200], f"/labs/{l['id']}/", extra, social_img,
                f"{l['name']}: {tagline}"[:300]) + f"""<main id="main" data-lab-page="{esc(l['id'])}">
  <section class="{hero_cls}">
    <div class="wrap hero-grid">
      <div class="hero-main">
        <p class="crumbs"><a href="/">Atlas</a> <span>/</span> <a href="/#{esc(l['id'])}">{esc(l['region'])}</a>{feat_pill}</p>
        <div class="id-row">{logo_html(l)}<p class="eyebrow"><span class="dot" style="background:{TYPE_COLOR[l['type']]}"></span>{esc(TYPES[l['type']])} · {esc(loc)}</p></div>
        <h1>{esc(l['name'])}{alias}</h1>
        <p class="lede">{esc(tagline)}</p>
        <div class="tags">{tags}</div>
        <div class="actions">{"".join(acts)}</div>
      </div>
      <div class="hero-map"><div class="mini" id="mini"></div><p class="pinlabel">{icon("pin", 14)} {esc(loc)}</p></div>
    </div>
    <div class="wrap"><dl class="stats-strip">{stats_html}</dl></div>
  </section>
  {notice_html}
  <div class="wrap lab-layout">
    <nav class="toc" aria-label="On this page"><span class="eyebrow">On this page</span>{toc_html}</nav>
    <div class="lab-body">{"".join(sections)}</div>
  </div>
{technologies}
  {reuse}
  <section class="wrap nearby"><h2>Labs nearby</h2><div class="nb-grid">{nearby}</div></section>
</main>
""" + foot()


STATUS_LABEL = {"open": "Open", "mixed": "Mixed", "restricted": "Restricted", "unstated": "Not stated"}
FRESH_LABEL = {"active": "Active", "quiet": "Quiet", "dormant": "Dormant"}


def lic_tile(title, d, hint):
    if not d: return f'<div class="otile none"><div class="otop"><b>{title}</b><span class="spill s-none">No data</span></div><p class="ohint">{hint}</p></div>'
    st = d.get("status") or "unstated"
    chips = "".join(f'<span class="lchip {esc(c["cls"])}">{esc(c["name"])}<i>{c["count"]}</i></span>' for c in d["chips"])
    return (f'<div class="otile"><div class="otop"><b>{title}</b><span class="spill s-{st}">{STATUS_LABEL.get(st, "Not stated")}</span></div>'
            f'<div class="lchips">{chips}</div><p class="ohint">{esc(hint)}</p></div>')


def open_section(l):
    lic = l.get("lic")
    if not lic and not l["openness"]: return ""
    tiles = ""
    if lic:
        tiles = ('<div class="open-grid">'
                 + lic_tile("Weights", lic.get("weights"), f'From the {lic["weights"]["sample"]} most downloaded of {lic["weights"]["n"]:,} models on Hugging Face.' if lic.get("weights") else "No models found on Hugging Face.")
                 + lic_tile("Code", lic.get("code"), f'From the {lic["code"]["sample"]} most starred of {lic["code"]["n"]:,} public GitHub repos.' if lic.get("code") else "No public GitHub repositories found.")
                 + lic_tile("Data", lic.get("data"), f'From the {lic["data"]["sample"]} newest of {lic["data"]["n"]:,} datasets on Hugging Face.' if lic.get("data") else "No datasets found on Hugging Face.")
                 + "</div>")
        tiles += f'<p class="fine">Licence tags as published on GitHub and Hugging Face, checked {esc(lic.get("as_of"))}. Open means mostly permissive or copyleft licences; Mixed means a blend; Restricted means mostly custom or non-commercial terms.</p>'
    note = f'<p class="open-note">{esc(l["openness"])}</p>' if l["openness"] else ""
    return tiles + note


def fresh_section(l):
    f = l.get("fresh")
    if not f: return ""
    cards = []
    lt = f.get("latest")
    if lt:
        cards.append(f'<div class="fcard"><span class="eyebrow">Latest upload</span>{ext(lt["url"], esc(lt["name"]), "fname")}<small>{esc(lt["kind"].title())} on Hugging Face · {esc(lt["date"])} · {ago_span(lt["date"], lt.get("days"))}</small></div>')
    lr = f.get("latest_repo")
    if lr and lr.get("pushed"):
        cards.append(f'<div class="fcard"><span class="eyebrow">Latest code push</span>{ext(lr["url"], esc(lr["name"]), "fname")}<small>{esc(lr["pushed"][:10])} · {ago_span(lr["pushed"][:10])}</small></div>')
    if f.get("recent_repos_90d") is not None:
        cards.append(f'<div class="fcard"><span class="eyebrow">Repos updated, last 90 days</span><b class="fbig">{f["recent_repos_90d"]}</b><small>public GitHub repositories with new commits</small></div>')
    head = f'<p class="fstate f-{f["status"]}"><span class="fdot f-{f["status"]}"></span>{FRESH_LABEL[f["status"]]}: last public activity {ago_span(f["last_activity"], f["days"])} ({esc(f["last_activity"])})</p>'
    return head + f'<div class="fgrid">{"".join(cards)}</div><p class="fine">Based on public GitHub pushes and Hugging Face uploads, refreshed daily.</p>'


def hf_metrics_section(l):
    h = l.get("hf_stats")
    if not h or h.get("total_downloads_30d") is None:
        return ""
    dl_30d = int(h.get("total_downloads_30d") or 0)
    dl_all = int(h.get("total_downloads_all_time") or dl_30d)
    m_30d = int(h.get("model_downloads_30d") or 0)
    d_30d = int(h.get("dataset_downloads_30d") or 0)
    m_all = int(h.get("model_downloads_all_time") or m_30d)
    d_all = int(h.get("dataset_downloads_all_time") or d_30d)
    likes = int(h.get("total_likes") or 0)
    models = int(h.get("models") or 0)
    datasets = int(h.get("datasets") or 0)
    spaces = int(h.get("spaces") or 0)
    total_releases = models + datasets + spaces

    sampled_note = ""
    if (h.get("models_sampled") and models > h["models_sampled"]) or (h.get("datasets_sampled") and datasets > h["datasets_sampled"]):
        sampled_note = " (top 100 models & datasets)"

    cards = [
        f'<div class="fcard"><span class="eyebrow">Downloads · 30 days</span><b class="fbig" title="{dl_30d:,}">{esc(fmt_count(dl_30d))}</b><small>{esc(fmt_count(m_30d))} models · {esc(fmt_count(d_30d))} datasets</small></div>',
        f'<div class="fcard"><span class="eyebrow">All-time downloads</span><b class="fbig" title="{dl_all:,}">{esc(fmt_count(dl_all))}</b><small>{esc(fmt_count(m_all))} models · {esc(fmt_count(d_all))} datasets</small></div>',
        f'<div class="fcard"><span class="eyebrow">Public releases</span><b class="fbig">{esc(fmt_count(total_releases))}</b><small>{models:,} models · {datasets:,} datasets · {spaces:,} spaces</small></div>',
        f'<div class="fcard"><span class="eyebrow">Community likes</span><b class="fbig">{esc(fmt_count(likes))}</b><small>' + (f'{h["followers"]:,} org followers on HF' if isinstance(h.get("followers"), int) else 'across public models &amp; datasets') + '</small></div>',
    ]

    def _top_list(title, rows, org):
        if not rows: return ""
        items_html = []
        for r in rows[:5]:
            rid = r.get("id") or ""
            short_id = rid.split("/", 1)[1] if "/" in rid and rid.lower().startswith(org.lower() + "/") else rid
            url = clean_url(r.get("url"))
            link = ext(url, esc(short_id), "hf-mname") if url else f'<span class="hf-mname">{esc(short_id)}</span>'
            r30 = int(r.get("downloads_30d") or 0)
            rall = int(r.get("downloads_all_time") or r30)
            rlk = int(r.get("likes") or 0)
            meta = f'<span class="hf-mstat" title="{r30:,} in last 30 days">{esc(fmt_count(r30))} <i>30d</i></span>'
            if rall > r30:
                meta += f'<span class="hf-mstat" title="{rall:,} all time">{esc(fmt_count(rall))} <i>all</i></span>'
            if rlk > 0:
                meta += f'<span class="hf-mstat hf-mlike" title="{rlk:,} likes">♥ {esc(fmt_count(rlk))}</span>'
            items_html.append(f'<li>{link}<span class="hf-mmeta">{meta}</span></li>')
        return f'<div class="hf-top"><span class="eyebrow">{esc(title)}</span><ul class="hf-top-list">{"".join(items_html)}</ul></div>'

    top_m = _top_list("Most downloaded models", h.get("top_models") or [], h["org"])
    top_d = _top_list("Most downloaded datasets", (h.get("top_datasets") or [])[:3], h["org"])
    top_grid = f'<div class="hf-top-grid">{top_m}{top_d}</div>' if (top_m or top_d) else ""
    org_link = ext(f'https://huggingface.co/{h["org"]}', esc(h["org"]))
    fine = f'<p class="fine">Public Hugging Face Hub metrics for {org_link}{sampled_note}, synced daily via GitHub Actions (checked {esc(h.get("as_of") or TODAY)}).</p>'
    return f'<div class="fgrid">{"".join(cards)}</div>{top_grid}{fine}'


def ago_span(iso, days=None):
    d = days if days is not None else days_since(iso)
    return f'<span data-ago="{esc(iso)}">{esc(ago(d))}</span>'


def fresh_dot(l):
    f = l.get("fresh")
    if not f: return ""
    lbl = FRESH_LABEL[f["status"]]
    return f'<span class="fbadge f-{f["status"]}" title="{lbl}: last public activity {esc(ago(f["days"]))}"><span class="fdot f-{f["status"]}" aria-hidden="true"></span>{lbl}</span>'


def card(l):
    loc = ", ".join(x for x in (l["city"], l["country"]) if x)
    hay = " ".join([l["name"], l["alias"] or "", l["city"], l["country"], l["region"], l["summary"], " ".join(l["focus"]), TYPES[l["type"]]]).lower()
    tags = "".join(f'<span class="tag">{esc(f)}</span>' for f in l["focus"][:3])
    return (f'<a class="card" href="/labs/{esc(l["id"])}/" data-id="{esc(l["id"])}" data-type="{esc(l["type"])}" '
            f'data-region="{esc(l["region"])}" data-focus="{esc("|".join(f.lower() for f in l["focus"]))}" data-search="{esc(hay)}">'
            f'<span class="card-top">{logo_html(l, "logo sm")}<span class="loc">{esc(TYPES[l["type"]])}<br>{esc(loc)}</span>{fresh_dot(l)}</span>'
            f'<h3>{esc(l["name"])}</h3><p>{esc(l["tagline"] or l["summary"])}</p><span class="tags">{tags}</span></a>')


def index_page(labs):
    regions = sorted({l["region"] for l in labs})
    order = ["Europe", "North America", "Latin America", "Asia", "Middle East", "Africa", "Oceania", "Other"]
    regions.sort(key=lambda r: order.index(r) if r in order else 99)
    countries = len({l["country"] for l in labs})
    foc = {}
    for l in labs:
        for f in l["focus"]:
            foc[f.lower()] = foc.get(f.lower(), 0) + 1
    top_focus = [f for f, _ in sorted(foc.items(), key=lambda kv: (-kv[1], kv[0])) if foc[f] >= 3][:40]
    type_counts = {t: sum(1 for l in labs if l["type"] == t) for t in TYPES}
    chips = '<button type="button" class="chip" data-type="all" aria-pressed="true">All</button>' + "".join(
        f'<button type="button" class="chip" data-type="{t}" aria-pressed="false">{esc(TYPES[t])}</button>' for t in TYPES if type_counts[t])
    ropts = '<option value="all">All regions</option>' + "".join(f'<option value="{esc(r)}">{esc(r)} ({sum(1 for l in labs if l["region"] == r)})</option>' for r in regions)
    fopts = '<option value="all">All focus areas</option>' + "".join(f'<option value="{esc(f)}">{esc(f)}</option>' for f in top_focus)
    legend = "".join(
        f'<button type="button" class="leg-btn" data-type="{t}" aria-pressed="false"><i style="background:{TYPE_COLOR[t]}"></i>{esc(TYPES[t])}</button>'
        for t in TYPES if type_counts[t])
    region_pills = '<button type="button" class="rpill" data-region="all" aria-pressed="true">World</button>' + "".join(
        f'<button type="button" class="rpill" data-region="{esc(r)}" aria-pressed="false">{esc(r)}</button>' for r in regions)
    ordered_labs = sorted(labs, key=lambda l: (
        l["fresh"]["days"] if (l.get("fresh") and l["fresh"].get("days") is not None) else 99999,
        sort_name_key(l["name"]),
    ))
    cards = "".join(card(l) for l in ordered_labs)
    recent = sorted([l for l in labs if (l.get("fresh") or {}).get("latest") and (l["fresh"]["latest"].get("days") if l["fresh"]["latest"].get("days") is not None else 999) <= 60],
                    key=lambda l: l["fresh"]["latest"]["days"])[:10]
    rail = "".join(
        f'<div class="rcard"><a class="rhead" href="/labs/{esc(l["id"])}/">{logo_html(l, "logo sm")}<span><b>{esc(l["name"])}</b><small>{ago_span(l["fresh"]["latest"]["date"], l["fresh"]["latest"]["days"])}</small></span></a>'
        f'{ext(l["fresh"]["latest"]["url"], esc(l["fresh"]["latest"]["name"].split("/")[-1]), "rname")}'
        f'<div class="rmeta"><span class="rkind rkind-{esc(l["fresh"]["latest"]["kind"])}">{esc(l["fresh"]["latest"]["kind"].title())}</span>'
        f'{ext(l["fresh"]["latest"]["url"], "Hugging Face " + icon("arrow", 12), "rhf")}</div></div>' for l in recent)
    recent_html = (
        f'<section class="wrap recent" id="recent-section">'
        f'<div class="rtitle"><div><h2>New from the labs</h2><p>Models and datasets published in the last 60 days.</p></div>'
        f'<div class="rail-nav"><button type="button" class="rnav" id="rail-prev" aria-label="Scroll left" disabled>‹</button>'
        f'<button type="button" class="rnav" id="rail-next" aria-label="Scroll right">›</button></div></div>'
        f'<div class="rail-wrap"><div class="rail" id="rail">{rail}</div></div></section>'
        if recent else ""
    )
    n_active = sum(1 for l in labs if (l.get("fresh") or {}).get("status") == "active")
    title = "Open Labs Atlas · AI research around the world"
    desc = f"Explore {len(labs)} AI research teams in {countries} countries and the model weights, code, and datasets they publish."
    return head(title, desc, "/") + f"""<main id="main">
  <section class="intro">
    <p class="eyebrow">Open Labs Atlas</p>
    <h1>The open frontier of intelligence.</h1>
    <p class="lede">A world map of independent labs releasing open weights, open code and open data, with a page for each. <a href="/connections/">See how labs build on each other →</a></p>
    <div class="stats">
      <div class="stat"><b>{len(labs)}</b><span>labs</span></div>
      <div class="stat"><b>{countries}</b><span>countries</span></div>
      <div class="stat"><b>{len(regions)}</b><span>regions</span></div>
    </div>
  </section>
  <div class="mapwrap">
    <div class="map" id="map">
      <div class="map-regions" role="group" aria-label="Jump to region">{region_pills}</div>
      <div class="map-ui"><button id="zin" aria-label="Zoom in">+</button><button id="zout" aria-label="Zoom out">−</button><button id="zreset" aria-label="Reset view">⟲</button><a class="mbtn" href="/map/" title="Full-page map" aria-label="Open full-page map">⤢</a></div>
      <div class="hint" id="hint" aria-hidden="true">Hold Ctrl or ⌘ and scroll to zoom</div>
      <a class="tip" id="tip" href="#" role="tooltip" tabindex="-1"></a>
    </div>
    <div class="legend" role="group" aria-label="Filter by organisation type">{legend}</div>
    <div class="peek" id="peek" aria-live="polite"></div>
  </div>
  <div class="toolbar">
    <div class="wrap">
      <div class="tb-main">
        <div class="search"><input id="q" type="search" placeholder="Search labs, places, topics" aria-label="Search labs"></div>
        <select class="sel" id="region" aria-label="Region">{ropts}</select>
        <select class="sel" id="focus" aria-label="Focus area">{fopts}</select>
        <details class="more-filters" id="more-filters">
          <summary class="chip">Filters<span class="fcount" id="fcount" hidden>0</span></summary>
          <div class="mf-pop">
            <label><span>Activity</span><select class="sel" id="activity" aria-label="Activity"><option value="all">Any activity</option><option value="active">Active, last 90 days ({n_active})</option><option value="quiet">Quiet, under a year</option><option value="dormant">Dormant, over a year</option></select></label>
            <label><span>Weights licence</span><select class="sel" id="weights" aria-label="Weights licence"><option value="all">Any weights licence</option><option value="open">Open weights</option><option value="mixed">Mixed licences</option><option value="restricted">Restricted licences</option></select></label>
            <label><span>Sort by</span><select class="sel" id="sort" aria-label="Sort"><option value="recent" selected>Recently active</option><option value="name">A to Z</option></select></label>
          </div>
        </details>
        <button class="chip" id="shuffle" type="button">Surprise me</button>
        <button class="chip clear-btn" id="clear-filters" type="button" hidden>Clear filters</button>
        <span class="count" id="count" aria-live="polite">{len(labs)} labs</span>
      </div>
      <div class="chips" role="group" aria-label="Type">{chips}</div>
    </div>
  </div>
  {recent_html}
  <section class="list wrap">
    <div class="grid" id="grid">{cards}</div>
    <div class="empty" id="empty" hidden>
      <p>No labs match your current filters.</p>
      <div class="empty-actions">
        <button class="btn small" id="empty-clear" type="button">Clear filters</button>
        <a class="btn small ghost" href="{SUGGEST_URL}" target="_blank" rel="noopener">Suggest a lab on GitHub →</a>
      </div>
    </div>
    <p class="suggest-bar">Missing an open-source AI lab? <a href="{SUGGEST_URL}" target="_blank" rel="noopener">Suggest a lab on GitHub →</a></p>
  </section>
</main>
""" + foot()


def map_page(labs):
    regions = sorted({l["region"] for l in labs})
    order = ["Europe", "North America", "Latin America", "Asia", "Middle East", "Africa", "Oceania", "Other"]
    regions.sort(key=lambda r: order.index(r) if r in order else 99)
    foc = {}
    for l in labs:
        for f in l["focus"]:
            foc[f.lower()] = foc.get(f.lower(), 0) + 1
    top_focus = [f for f, _ in sorted(foc.items(), key=lambda kv: (-kv[1], kv[0])) if foc[f] >= 3][:40]
    type_counts = {t: sum(1 for l in labs if l["type"] == t) for t in TYPES}
    chips = '<button type="button" class="chip" data-type="all" aria-pressed="true">All</button>' + "".join(
        f'<button type="button" class="chip" data-type="{t}" aria-pressed="false">{esc(TYPES[t])}</button>' for t in TYPES if type_counts[t])
    ropts = '<option value="all">All regions</option>' + "".join(f'<option value="{esc(r)}">{esc(r)} ({sum(1 for l in labs if l["region"] == r)})</option>' for r in regions)
    fopts = '<option value="all">All focus areas</option>' + "".join(f'<option value="{esc(f)}">{esc(f)}</option>' for f in top_focus)
    legend = "".join(
        f'<button type="button" class="leg-btn" data-type="{t}" aria-pressed="false"><i style="background:{TYPE_COLOR[t]}"></i>{esc(TYPES[t])}</button>'
        for t in TYPES if type_counts[t])
    desc = f"Full-page world map of {len(labs)} independent AI labs committed to open source. Search, filter and zoom to find labs near you."
    return head("Full map · Open Labs Atlas", desc, "/map/", body_class="fullmap") + f"""<main id="main">
  <div class="map full" id="map" data-full data-free-zoom>
    <details class="fm-panel" open>
      <summary><span>Search and filters</span><span class="count" id="count" aria-live="polite">{len(labs)} labs</span></summary>
      <div class="fm-body">
        <input id="q" type="search" placeholder="Search labs, places, topics" aria-label="Search labs">
        <div class="chips" role="group" aria-label="Type">{chips}</div>
        <div class="fm-row"><select class="sel" id="region" aria-label="Region">{ropts}</select><select class="sel" id="focus" aria-label="Focus area">{fopts}</select></div>
        <div class="fm-row"><button class="chip" id="shuffle" type="button">Surprise me</button><button class="chip clear-btn" id="clear-filters" type="button" hidden>Clear filters</button><a class="chip" href="/">List view</a></div>
      </div>
    </details>
    <div class="map-ui"><button id="zin" aria-label="Zoom in">+</button><button id="zout" aria-label="Zoom out">−</button><button id="zreset" aria-label="Reset view">⟲</button><a class="mbtn" href="/" title="Back to list" aria-label="Back to the list view">×</a></div>
    <div class="legend" role="group" aria-label="Filter by organisation type">{legend}</div>
    <a class="tip" id="tip" href="#" role="tooltip" tabindex="-1"></a>
    <div class="peek" id="peek" aria-live="polite"></div>
  </div>
</main>
""" + scripts()


def impact_page(labs):
    hf_labs = [l for l in labs if (l.get("hf_stats") or {}).get("total_downloads_30d") is not None]
    hf_labs.sort(key=lambda l: (
        -(l["hf_stats"].get("total_downloads_30d") or 0),
        -(l["hf_stats"].get("total_downloads_all_time") or 0),
        sort_name_key(l["name"]),
    ))

    tot_30d = sum(int(l["hf_stats"].get("total_downloads_30d") or 0) for l in hf_labs)
    tot_all = sum(int(l["hf_stats"].get("total_downloads_all_time") or 0) for l in hf_labs)
    tot_models = sum(int(l["hf_stats"].get("models") or 0) for l in hf_labs)
    tot_datasets = sum(int(l["hf_stats"].get("datasets") or 0) for l in hf_labs)
    tot_spaces = sum(int(l["hf_stats"].get("spaces") or 0) for l in hf_labs)
    tot_likes = sum(int(l["hf_stats"].get("total_likes") or 0) for l in hf_labs)
    max_log = max((math.log10((l["hf_stats"].get("total_downloads_30d") or 0) + 1) for l in hf_labs), default=1.0) or 1.0

    regions = sorted({l["region"] for l in hf_labs})
    order = ["Europe", "North America", "Latin America", "Asia", "Middle East", "Africa", "Oceania", "Other"]
    regions.sort(key=lambda r: order.index(r) if r in order else 99)
    ropts = '<option value="all">All regions</option>' + "".join(
        f'<option value="{esc(r)}">{esc(r)} ({sum(1 for l in hf_labs if l["region"] == r)})</option>' for r in regions
    )
    type_counts = {t: sum(1 for l in hf_labs if l["type"] == t) for t in TYPES}
    chips = '<button type="button" class="chip" data-imp-type="all" aria-pressed="true">All</button>' + "".join(
        f'<button type="button" class="chip" data-imp-type="{t}" aria-pressed="false"><span class="dot" style="background:{TYPE_COLOR[t]}"></span>{esc(TYPES[t])} <i>{type_counts[t]}</i></button>'
        for t in TYPES if type_counts[t]
    )

    rows_html = []
    for l in hf_labs:
        h = l["hf_stats"]
        dl30 = int(h.get("total_downloads_30d") or 0)
        dlall = int(h.get("total_downloads_all_time") or dl30)
        m_cnt = int(h.get("models") or 0)
        d_cnt = int(h.get("datasets") or 0)
        s_cnt = int(h.get("spaces") or 0)
        rels = m_cnt + d_cnt + s_cnt
        likes = int(h.get("total_likes") or 0)
        org = h.get("org") or ""
        loc = ", ".join(x for x in (l["city"], l["country"]) if x)
        top_m = (h.get("top_models") or [None])[0]
        top_html = ""
        if top_m and top_m.get("id"):
            tid = top_m["id"]
            short_tid = tid.split("/", 1)[1] if "/" in tid and tid.lower().startswith(org.lower() + "/") else tid
            top_html = f'<span class="imp-top">Top: {ext(top_m["url"], esc(short_tid))}</span>'
        pct = round(100.0 * math.log10(dl30 + 1) / max_log, 1) if dl30 > 0 else 0
        hay = " ".join([l["name"], l["alias"] or "", l["country"], l["city"], l["region"], org, TYPES[l["type"]], (top_m or {}).get("id") or ""]).lower()
        rows_html.append(
            f'<article class="imp-row" data-id="{esc(l["id"])}" data-name="{esc(l["name"].lower())}" data-type="{esc(l["type"])}" '
            f'data-region="{esc(l["region"])}" data-search="{esc(hay)}" '
            f'data-dl30="{dl30}" data-dlall="{dlall}" data-rels="{rels}" data-likes="{likes}">'
            f'<div class="imp-main">'
            f'<a class="imp-lab" href="/labs/{esc(l["id"])}/">{logo_html(l, "logo sm")}'
            f'<span><b>{esc(l["name"])}</b><small><span class="dot" style="background:{TYPE_COLOR[l["type"]]}"></span>{esc(TYPES[l["type"]])} · {esc(loc or l["region"])}</small></span></a>'
            f'<div class="imp-bar-wrap"><div class="imp-bar" style="width:{pct}%" aria-hidden="true"></div>{top_html}</div>'
            f'</div>'
            f'<div class="imp-metrics">'
            f'<div class="imp-m" title="{dl30:,} downloads in last 30 days"><b>{esc(fmt_count(dl30))}</b><small>30 days</small></div>'
            f'<div class="imp-m" title="{dlall:,} all-time downloads"><b>{esc(fmt_count(dlall))}</b><small>All time</small></div>'
            f'<div class="imp-m" title="{m_cnt:,} models · {d_cnt:,} datasets · {s_cnt:,} spaces"><b>{esc(fmt_count(rels))}</b><small>{m_cnt:,}m · {d_cnt:,}d</small></div>'
            f'<div class="imp-m" title="{likes:,} community likes"><b>{esc(fmt_count(likes))}</b><small>Likes</small></div>'
            f'</div>'
            f'</article>'
        )

    summary = (
        f'<div class="fgrid imp-summary">'
        f'<div class="fcard"><span class="eyebrow">Community downloads · 30d</span><b class="fbig" title="{tot_30d:,}">{esc(fmt_count(tot_30d))}</b><small>shared openly across {len(hf_labs)} labs</small></div>'
        f'<div class="fcard"><span class="eyebrow">All-time downloads</span><b class="fbig" title="{tot_all:,}">{esc(fmt_count(tot_all))}</b><small>cumulative Hugging Face reach</small></div>'
        f'<div class="fcard"><span class="eyebrow">Open releases</span><b class="fbig">{esc(fmt_count(tot_models + tot_datasets + tot_spaces))}</b><small>{tot_models:,} models · {tot_datasets:,} datasets · {tot_spaces:,} spaces</small></div>'
        f'<div class="fcard"><span class="eyebrow">Community appreciation</span><b class="fbig" title="{tot_likes:,}">{esc(fmt_count(tot_likes))}</b><small>likes across open models &amp; datasets</small></div>'
        f'</div>'
    )

    return head(
        "Open Impact · Open Labs Atlas",
        "Shared open-source impact: models, datasets, and Hugging Face downloads across independent AI labs worldwide.",
        "/impact/",
    ) + f"""<main id="main" data-impact-page="1">
  <section class="hero wrap">
    <p class="eyebrow">Open Impact · Community Pulse</p>
    <h1>Shared open impact.</h1>
    <p class="lede">Models, datasets, and community downloads shared openly on Hugging Face by the labs in the Atlas — from national infrastructure and university groups to small independent collectives.</p>
    {summary}
    <p class="fine"><a href="/connections/">Explore documented reuse across labs →</a></p>
  </section>
  <div class="toolbar">
    <div class="wrap">
      <div class="tb-main">
        <div class="search"><input id="imp-q" type="search" placeholder="Search labs, countries, top models" aria-label="Search labs"></div>
        <select class="sel" id="imp-region" aria-label="Region">{ropts}</select>
        <select class="sel" id="imp-sort" aria-label="Sort by">
          <option value="dl30" selected>Sort: 30-day downloads</option>
          <option value="dlall">Sort: All-time downloads</option>
          <option value="rels">Sort: Public releases</option>
          <option value="likes">Sort: Community likes</option>
          <option value="name">Sort: A to Z</option>
        </select>
        <button class="chip clear-btn" id="imp-clear" type="button" hidden>Clear filters</button>
        <span class="count" id="imp-count" aria-live="polite">{len(hf_labs)} labs</span>
      </div>
      <div class="chips" role="group" aria-label="Type">{chips}</div>
    </div>
  </div>
  <section class="wrap imp-wrap">
    <div class="imp-list" id="imp-list">{"".join(rows_html)}</div>
    <div class="empty" id="imp-empty" hidden>
      <p>No labs match your current filters.</p>
      <div class="empty-actions"><button class="btn small" id="imp-empty-clear" type="button">Clear filters</button></div>
    </div>
    <p class="fine imp-note">Every open release counts — whether a regional language model, a national benchmark, or a widely adopted foundation model. Metrics reflect public Hugging Face Hub downloads (up to the top 100 models and datasets per organization), synced daily via GitHub Actions (last checked {TODAY}).</p>
  </section>
</main>
""" + foot() + scripts()


def community_page(labs):
    discord_labs = sorted(
        [l for l in labs if l.get("discord")],
        key=lambda l: (0 if l["id"] == "renaissance-labs" else 1, l["name"].lower()),
    )
    other_comm = sorted(
        [
            l for l in labs
            if not l.get("discord")
            and (
                any(
                    w in (l.get("contact_note") or "").lower()
                    for w in ("slack", "matrix", "zulip", "forum", "discourse", "telegram", "mailing", "element", "discussions", "github issues", "hugging face")
                )
            )
        ],
        key=lambda l: l["name"].lower(),
    )
    with_gh_or_hf = sum(1 for l in labs if l.get("github") or l.get("huggingface"))

    def discord_card(l):
        loc = ", ".join(x for x in (l.get("city"), l.get("country")) if x)
        note = l.get("discord_note") or l.get("tagline") or l.get("summary") or ""
        extras = []
        if l.get("huggingface"):
            extras.append(f'<a class="comm-mini" href="{esc(l["huggingface"])}" target="_blank" rel="noopener">Hugging Face ↗</a>')
        if l.get("github"):
            extras.append(f'<a class="comm-mini" href="{esc(l["github"])}" target="_blank" rel="noopener">GitHub ↗</a>')
        extra_html = "".join(extras)
        return (
            f'<article class="comm-card">'
            f'<div class="comm-head">'
            f'<a class="comm-lab" href="/labs/{l["id"]}/">{logo_html(l, "sm")}'
            f'<div><h3>{esc(l["name"])}</h3><small>{esc(loc)} · {esc(str(l.get("type") or "").replace("_", " ").replace("-", " ").title())}</small></div></a>'
            f'</div>'
            f'<p class="comm-note">{esc(note[:220])}</p>'
            f'<div class="comm-actions">'
            f'<a class="comm-join" href="{esc(l["discord"])}" target="_blank" rel="noopener">Join Discord ↗</a>'
            f'{extra_html}'
            f'</div>'
            f'</article>'
        )

    def other_row(l):
        loc = ", ".join(x for x in (l.get("city"), l.get("country")) if x)
        note = l.get("contact_note") or l.get("summary") or ""
        links = []
        if l.get("github"):
            links.append(f'<a href="{esc(l["github"])}" target="_blank" rel="noopener">GitHub ↗</a>')
        if l.get("huggingface"):
            links.append(f'<a href="{esc(l["huggingface"])}" target="_blank" rel="noopener">Hugging Face ↗</a>')
        if l.get("website"):
            links.append(f'<a href="{esc(l["website"])}" target="_blank" rel="noopener">Website ↗</a>')
        return (
            f'<tr>'
            f'<td><a href="/labs/{l["id"]}/"><b>{esc(l["name"])}</b></a><br><small>{esc(loc)}</small></td>'
            f'<td>{esc(note[:200])}</td>'
            f'<td class="comm-links">{" · ".join(links)}</td>'
            f'</tr>'
        )

    style = """<style>
.comm-wrap{padding:32px 0 64px}
.comm-stats{display:flex;flex-wrap:wrap;gap:14px;margin:22px 0 28px}
.comm-stat{background:rgba(154,122,72,.08);border:1px solid rgba(28,26,23,.12);border-radius:10px;padding:12px 18px;min-width:170px}
.comm-stat b{display:block;font-family:var(--serif,Fraunces,Georgia,serif);font-size:1.65rem;line-height:1.1}
.comm-stat small{color:var(--muted,#6b6357);font-size:.84rem}
.comm-how{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:16px;margin:16px 0 38px}
.comm-how-card{background:rgba(255,255,255,.55);border:1px solid rgba(28,26,23,.11);border-radius:12px;padding:18px 20px}
.comm-how-card h3{margin:0 0 8px;font-size:1.05rem}
.comm-how-card p{margin:0;color:var(--muted,#575046);font-size:.92rem;line-height:1.55}
.comm-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:16px;margin:18px 0 42px}
.comm-card{background:rgba(255,255,255,.65);border:1px solid rgba(28,26,23,.12);border-radius:12px;padding:16px 18px;display:flex;flex-direction:column;gap:12px}
.comm-lab{display:flex;align-items:center;gap:12px;text-decoration:none;color:inherit}
.comm-lab h3{margin:0;font-size:1.05rem;line-height:1.25}
.comm-lab small{color:var(--muted,#6b6357);font-size:.82rem}
.comm-note{margin:0;font-size:.9rem;line-height:1.5;color:#3d372f;flex:1}
.comm-actions{display:flex;flex-wrap:wrap;align-items:center;gap:8px;padding-top:4px}
.comm-join{display:inline-flex;align-items:center;padding:6px 12px;border-radius:999px;background:#1f6f43;color:#fdfaf3;text-decoration:none;font-size:.84rem;font-weight:600}
.comm-join:hover{background:#185835}
.comm-mini{display:inline-flex;align-items:center;padding:5px 10px;border-radius:999px;border:1px solid rgba(28,26,23,.18);color:inherit;text-decoration:none;font-size:.8rem}
.comm-mini:hover{border-color:#9a7a48}
.comm-table{width:100%;border-collapse:collapse;margin-top:14px;font-size:.92rem}
.comm-table th,.comm-table td{text-align:left;padding:10px 12px;border-bottom:1px solid rgba(28,26,23,.1);vertical-align:top}
.comm-table th{font-size:.8rem;text-transform:uppercase;letter-spacing:.04em;color:var(--muted,#6b6357)}
.comm-links a{white-space:nowrap}
</style>"""

    return (
        head(
            "Open AI Lab Communities & Discord Directory · Renaissance Labs",
            f"Directory of {len(discord_labs)} independent open AI labs with public Discord servers and open community platforms, plus how each community works.",
            "/community/",
            extra=style,
        )
        + f"""<main id="main" class="wrap comm-wrap">
  <p class="eyebrow">Community directory</p>
  <h1>Where open AI labs gather.</h1>
  <p class="lede" style="max-width:68ch;margin-top:10px">Independent open-source AI research happens in public chat servers, issue trackers, and model hubs. Below are all <strong>{len(discord_labs)}</strong> labs in the Open Labs Atlas with a verified public Discord server, alongside how open AI lab communities operate.</p>

  <div class="comm-stats">
    <div class="comm-stat"><b>{len(discord_labs)}</b><small>Labs with public Discord servers</small></div>
    <div class="comm-stat"><b>{with_gh_or_hf}</b><small>Labs on GitHub or Hugging Face</small></div>
    <div class="comm-stat"><b>{len(labs)}</b><small>Total independent labs in Atlas</small></div>
  </div>

  <section>
    <h2>How open AI lab communities work</h2>
    <div class="comm-how">
      <div class="comm-how-card">
        <h3>Discord research servers</h3>
        <p>Used for live coordination across time zones: active training-run channels, dataset curation working groups, evaluation debugging, and weekly voice office hours. Most labs welcome newcomers who read pinned notes and bring concrete experiments or PRs.</p>
      </div>
      <div class="comm-how-card">
        <h3>GitHub Issues, PRs &amp; Discussions</h3>
        <p>The asynchronous system of record for code, training recipes, and architecture proposals. Reproducible minimal bug reports, benchmark scripts, and documentation fixes are the fastest way to earn trust with maintainers.</p>
      </div>
      <div class="comm-how-card">
        <h3>Hugging Face Orgs &amp; Community tabs</h3>
        <p>Every model and dataset repo has a public Community tab for license questions, quantization PRs, evaluation results, and data-quality reports tied directly to a specific revision.</p>
      </div>
    </div>
  </section>

  <section id="discord">
    <h2>Labs with public Discord servers ({len(discord_labs)})</h2>
    <div class="comm-grid">
      {"".join(discord_card(l) for l in discord_labs)}
    </div>
  </section>

  <section id="other-platforms">
    <h2>Open GitHub, Hugging Face &amp; forum communities ({len(other_comm)})</h2>
    <p style="color:var(--muted,#6b6357);max-width:68ch">Labs that do not run a public Discord server and instead coordinate publicly through GitHub issues, Hugging Face discussions, or open forums.</p>
    <table class="comm-table">
      <thead><tr><th>Lab</th><th>How the community works</th><th>Channels</th></tr></thead>
      <tbody>{"".join(other_row(l) for l in other_comm)}</tbody>
    </table>
  </section>

  <p class="fine" style="margin-top:32px">Know an open AI lab with a public Discord, Slack, Matrix, or Zulip community missing from this list? <a href="{SUGGEST_URL}" target="_blank" rel="noopener">Suggest it on GitHub</a> or share it in the <a href="https://discord.gg/6JUezWZbAm" target="_blank" rel="noopener">Renaissance Labs Discord</a>.</p>
</main>
"""
        + foot()
    )


def about_page(labs):
    countries = len({l["country"] for l in labs})
    return head("About the Open Labs Atlas · Renaissance Labs", "How the Open Labs Atlas is compiled, what counts as an independent open source lab, and how to get listed.", "/about/") + f"""<main id="main" class="about wrap">
  <p class="eyebrow">About</p>
  <h1>An atlas of independent open AI.</h1>
  <div class="prose" style="margin-top:24px">
    <p>The Open Labs Atlas is a public directory by <a href="https://renaissancelabs.eu/">Renaissance Labs</a>. It lists {len(labs)} labs across {countries} countries that build AI in the open and are not owned by a big technology company. We made it because the people doing this work are scattered across Discord servers, Hugging Face orgs and small offices, and there was no single place to find them.</p>
    <h2>What counts</h2>
    <p>A lab is listed when it is independent (a nonprofit, an independent company, a community collective, an institute or a standalone academic lab), works on AI models, data, tooling or infrastructure, and has a public record of releasing open weights, open code or open datasets. We check this on its own website, Hugging Face and GitHub pages. Subsidiaries of large technology companies are left out.</p>
    <h2>Contact details and people</h2>
    <p>We only show channels the lab publishes itself: its website, Hugging Face and GitHub organisations, social accounts, and an organisation email address when the lab prints one on its own site. People are listed by name and role only when the lab or their own public profile makes that information public. We do not list personal email addresses or phone numbers.</p>
    <h2>Corrections and additions</h2>
    <p>Information changes quickly. If a lab is missing, <a href="{SUGGEST_URL}" target="_blank" rel="noopener">suggest it on GitHub</a>; if something is wrong or out of date, <a href="{CORRECT_URL}" target="_blank" rel="noopener">report a correction</a> or tell us on <a href="https://discord.gg/6JUezWZbAm" target="_blank" rel="noopener">Discord</a>. Labs and people can also ask to be removed. The full dataset is available as <a href="/labs.csv">CSV</a> and <a href="/data/labs.json">JSON</a>.</p>
  </div>
</main>
""" + foot()


def spark_svg(pr, cls="spark"):
    cal = ((pr.get("activity") or {}).get("github") or {}).get("calendar")
    if not (cal and cal.get("weeks")): return ""
    tot = [sum(w) for w in cal["weeks"]]
    mx = max(tot) or 1
    if mx < 1: return ""
    pts = " ".join(f"{i*3},{22 - int(20*t/mx)}" for i, t in enumerate(tot))
    return f'<svg class="{cls}" viewBox="0 0 {len(tot)*3} 24" preserveAspectRatio="none" aria-hidden="true"><polyline points="{pts}" fill="none" stroke="#c79a3f" stroke-width="1.6"/></svg>'


SHADES = ["#efe6d2", "#f3e3b6", "#e6c46f", "#c79a3f", "#8c6a2a"]


def heatmap(cal):
    weeks = cal.get("weeks") or []
    if not weeks: return ""
    vals = sorted(v for w in weeks for v in w if v)
    qs = [vals[int(len(vals) * x)] for x in (0.25, 0.5, 0.75)] if vals else [0, 0, 0]
    def level(v):
        if not v: return 0
        return 1 if v <= qs[0] else 2 if v <= qs[1] else 3 if v <= qs[2] else 4
    cell, gap, top = 11, 3, 16
    w = len(weeks) * (cell + gap)
    out = []
    try:
        start = datetime.date.fromisoformat(cal.get("start"))
    except Exception:
        start = None
    last_m = None
    for x, wk in enumerate(weeks):
        if start:
            d = start + datetime.timedelta(days=7 * x)
            if d.month != last_m and (last_m is not None or d.day <= 7):
                out.append(f'<text x="{x*(cell+gap)}" y="10" font-size="10" fill="#958c80">{d.strftime("%b")}</text>')
            last_m = d.month
        for y, v in enumerate(wk):
            lv = level(v)
            xy = f'x="{x*(cell+gap)}" y="{top + y*(cell+gap)}"'
            out.append(f'<rect class="c{lv}" {xy}><title>{v}</title></rect>' if v else f'<rect class="c0" {xy}/>')
    h = top + 7 * (cell + gap)
    return f'<svg class="heat" viewBox="0 0 {w} {h}" role="img" aria-label="GitHub contributions over the past year">{"".join(out)}</svg>'


def bars(data, label):
    items = sorted((k, v) for k, v in (data or {}).items() if str(k).isdigit())[-10:]
    if not items: return ""
    mx = max(v for _, v in items) or 1
    bw, gap, hh = 34, 10, 86
    w = len(items) * (bw + gap)
    out = []
    for i, (k, v) in enumerate(items):
        bh = max(3, int(hh * v / mx))
        x = i * (bw + gap)
        out.append(f'<rect x="{x}" y="{hh-bh}" width="{bw}" height="{bh}" rx="4" fill="#c79a3f"><title>{k}: {v}</title></rect><text x="{x+bw/2}" y="{hh+16}" text-anchor="middle" font-size="11" fill="#958c80">{str(k)[2:]}</text>')
    return f'<svg class="bars" viewBox="0 0 {w} {hh+22}" role="img" aria-label="{esc(label)}">{"".join(out)}</svg>'


def fmt(n):
    try: n = int(n)
    except Exception: return "0"
    return f"{n/1000:.1f}k".replace(".0k", "k") if n >= 1000 else str(n)


def person_page(p, labs_by_id):
    a = p["activity"] or {}
    gh, hf, pp = a.get("github"), a.get("huggingface"), a.get("papers")
    h = p["handles"]
    primary = next((x for x in p["affiliations"] if x["current"]), p["affiliations"][0] if p["affiliations"] else None)
    sub = []
    for x in p["affiliations"][:3]:
        lab = labs_by_id.get(x["lab"]) if x["lab"] else None
        org = x["org"] or ""
        org_html = f'<a href="/labs/{esc(lab["id"])}/">{esc(lab["name"])}</a>' if lab else ("" if org.strip().lower() in ("independent", "independent researcher", "") else esc(org))
        label = esc(x["role"] or "") + (" at " if x.get("role") and org_html else "") + org_html
        if not label.strip(): label = "Independent"
        sub.append(label)
    kind_badge = '<span class="pill">Handle</span>' if p["kind"] == "handle" else ('<span class="pill alt">Independent</span>' if p["independent"] else "")
    av = f'<span class="logo"><img src="/assets/people/{esc(p["id"])}.png" alt="" width="96" height="96"></span>' if p["avatar"] else f'<span class="logo mono" style="--h:{sum(ord(c) for c in p["display"]) % 40 + 28}" aria-hidden="true">{esc(monogram(p["display"]))}</span>'
    links = []
    def lk(ic, label, url):
        if url: links.append(ext(url, f'{icon(ic, 16)} {label}', "btn ghost"))
    if h.get("github"): lk("github", "GitHub", f'https://github.com/{h["github"]}')
    if h.get("huggingface"): lk("hf", "Hugging Face", f'https://huggingface.co/{h["huggingface"]}')
    if h.get("scholar"): lk("paper", "Scholar", h["scholar"])
    if h.get("x"): lk("x", "X", f'https://x.com/{h["x"]}')
    lk("globe", "Website", h.get("website")); lk("linkedin", "LinkedIn", h.get("linkedin"))
    if p.get("cv"): lk("paper", "CV (PDF)", p["cv"])
    sections = []
    toc = []
    sents = p["bio"].split(". ")
    about_text = ". ".join(sents[1:]) if len(sents) > 1 else p["bio"]
    quote_html = f'<blockquote class="mission"><span class="eyebrow">Guiding note</span><p>“{esc(p["quote"])}”</p></blockquote>' if p.get("quote") else ""
    sections.append(f'<section class="blk" id="about"><h2>About</h2><div class="prose-lg"><p>{esc(about_text)}</p>{quote_html}</div>' + (f'<p class="fine" style="margin-top:14px">{esc(p["fame_basis"])}</p>' if p["independent"] and p["fame_basis"] else "") + '</section>')
    toc.append(("about", "About"))
    if p["known_for"]:
        sections.append('<section class="blk" id="known-for"><h2>Known for</h2><ol class="famous">' + "".join(f'<li><span class="n">{i:02d}</span><p>{esc(k)}</p></li>' for i, k in enumerate(p["known_for"], 1)) + "</ol></section>")
        toc.append(("known-for", "Known for"))
    if p.get("journey"):
        tlabels = {"ai": "AI & Engineering", "psych": "Psychology & Neuroscience", "lead": "Leadership & Awards"}
        j_chips = '<button type="button" class="chip" data-jtrack="all" aria-pressed="true">All (' + str(len(p["journey"])) + ')</button>' + "".join(
            f'<button type="button" class="chip" data-jtrack="{k}" aria-pressed="false">{esc(v)}</button>' for k, v in tlabels.items() if any(j.get("track") == k for j in p["journey"]))
        j_items = ""
        for j in p["journey"]:
            tr = j.get("track") or "ai"
            j_items += (f'<li data-track="{esc(tr)}"><span class="yr">{esc(j.get("year") or "")}</span>'
                        f'<div><div class="j-top"><h3>{esc(j["title"])}</h3><span class="jtag j-{esc(tr)}">{esc(tlabels.get(tr, tr))}</span></div>'
                        + (f'<small class="j-org">{esc(j["org"])}</small>' if j.get("org") else "")
                        + (f'<p>{esc(j["note"])}</p>' if j.get("note") else "") + '</div></li>')
        sections.append(f'<section class="blk" id="journey"><h2>Journey across two worlds</h2><div class="fbar" data-journey-bar><div class="chips" role="group" aria-label="Filter career track">{j_chips}</div><span class="count" id="jcount">{len(p["journey"])} milestones</span></div><ol class="timeline j-timeline" id="jlist">{j_items}</ol></section>')
        toc.append(("journey", "Journey"))
    if p.get("films"):
        f0 = p["films"][0]
        ftiles = "".join(
            f'<button type="button" class="ftile" data-yt="{esc(fm["id"])}" data-title="{esc(fm["title"])}" data-dur="{esc(fm.get("duration") or "")}" data-note="{esc(fm.get("note") or "")}" aria-pressed="{"true" if i == 0 else "false"}">'
            f'<img src="https://i.ytimg.com/vi/{esc(fm["id"])}/hqdefault.jpg" alt="" width="320" height="180" loading="lazy">'
            f'<span><b>{esc(fm["title"])}</b><small>{esc(fm.get("duration") or "")}</small></span></button>'
            for i, fm in enumerate(p["films"]))
        sections.append(
            f'<section class="blk" id="films"><h2>Films</h2>'
            f'<div class="fstage" id="fstage" data-yt="{esc(f0["id"])}">'
            f'<button type="button" class="fplay-wrap" id="fplay" aria-label="Play {esc(f0["title"])}">'
            f'<img id="fthumb" src="https://i.ytimg.com/vi/{esc(f0["id"])}/hqdefault.jpg" alt="{esc(f0["title"])}" width="640" height="360">'
            f'<span class="fplay-btn" aria-hidden="true">▶</span></button>'
            f'<div class="fcap"><b id="ftitle">{esc(f0["title"])}</b> <span id="fdur">{esc(f0.get("duration") or "")}</span><p id="fnote">{esc(f0.get("note") or "")}</p></div>'
            f'</div><div class="ftiles">{ftiles}</div></section>'
        )
        toc.append(("films", "Films"))
    if p.get("publications"):
        plabels = {"medical": "Medical LLMs", "speech": "Speech & Diagnostics", "psych": "Psychology & CBT"}
        p_chips = '<button type="button" class="chip" data-ptopic="all" aria-pressed="true">All (' + str(len(p["publications"])) + ')</button>' + "".join(
            f'<button type="button" class="chip" data-ptopic="{k}" aria-pressed="false">{esc(v)}</button>' for k, v in plabels.items() if any(pub.get("topic") == k for pub in p["publications"]))
        p_lis = ""
        for pub in p["publications"]:
            tp = pub.get("topic") or "medical"
            t_el = ext(pub["url"], esc(pub["title"]), "paper-title") if clean_url(pub.get("url")) else f'<span class="paper-title">{esc(pub["title"])}</span>'
            hay_p = f'{pub["title"]} {pub.get("venue") or ""} {pub.get("year") or ""}'.lower()
            p_lis += f'<li data-topic="{esc(tp)}" data-search="{esc(hay_p)}">{icon("paper", 20)}<div>{t_el}<small>{esc(pub.get("venue") or "")} · {esc(pub.get("year") or "")}</small></div></li>'
        sections.append(
            f'<section class="blk" id="publications"><h2>Selected publications</h2>'
            f'<div class="fbar"><div class="chips" role="group" aria-label="Filter publications">{p_chips}</div>'
            f'<input class="pfilter-in" id="pubq" type="search" placeholder="Filter papers..." aria-label="Filter publications"></div>'
            f'<ul class="papers" id="publist">{p_lis}</ul></section>'
        )
        toc.append(("publications", "Publications"))
    act_html = ""
    if gh and gh.get("calendar") and gh["calendar"].get("weeks"):
        c = gh["calendar"]
        repos = "".join(f'<li><div class="row-top">{ext(r["url"], esc(r["name"]), "row-name")}<span class="kind">&#9733; {fmt(r["stars"])}</span></div>' + (f'<p>{esc(r["description"])}</p>' if r.get("description") else "") + "</li>" for r in gh["top_repos"][:5] if r.get("stars"))
        langs = "".join(f'<span class="tag">{esc(x)}</span>' for x in gh.get("languages", []))
        act_html += f'<div class="act-card"><div class="act-head">{icon("github", 22)}<div><b>GitHub</b><small>{fmt(c["total"])} public contributions in the past year · {fmt(gh["followers"])} followers</small></div></div>{heatmap(c)}' + (f'<div class="tags" style="margin-top:14px">{langs}</div>' if langs else "") + (f'<ul class="mini-list">{repos}</ul>' if repos else "") + "</div>"
    if hf:
        top = "".join(f'<li><div class="row-top">{ext(t["url"], esc(t["name"]), "row-name")}<span class="kind">{esc(t["kind"])}</span></div><p>{fmt(t.get("downloads"))} downloads · {fmt(t.get("likes"))} likes</p></li>' for t in hf.get("top", [])[:5])
        act_html += f'<div class="act-card"><div class="act-head">{icon("hf", 22)}<div><b>Hugging Face</b><small>{fmt(hf.get("models"))} models · {fmt(hf.get("datasets"))} datasets · {fmt(hf.get("spaces"))} spaces · {fmt(hf.get("followers"))} followers</small></div></div>{bars(hf.get("created_by_year"), "Repositories created per year")}<p class="fine" style="margin-top:6px">Repositories created per year</p>' + (f'<ul class="mini-list">{top}</ul>' if top else "") + "</div>"
    if pp and pp.get("works"):
        tw = "".join(f'<li><div class="row-top">' + (ext(t["url"], esc(t["title"]), "row-name") if t.get("url") else f'<span class="row-name">{esc(t["title"])}</span>') + f'<span class="kind">{esc(t.get("year") or "")}</span></div><p>{fmt(t.get("cited_by"))} citations</p></li>' for t in pp.get("top_works", [])[:4] if t.get("title"))
        act_html += f'<div class="act-card"><div class="act-head">{icon("paper", 22)}<div><b>Research</b><small>{fmt(pp["works"])} works · {fmt(pp["cited_by"])} citations · h-index {pp.get("h_index") or "n/a"} (OpenAlex)</small></div></div>{bars(pp.get("works_by_year"), "Works per year")}<p class="fine" style="margin-top:6px">Works per year</p>' + (f'<ul class="mini-list">{tw}</ul>' if tw else "") + "</div>"
    if act_html:
        sections.append(f'<section class="blk" id="activity"><h2>Activity</h2><div class="acts">{act_html}</div><p class="fine">Public data only, fetched {esc(a.get("fetched") or "")}. GitHub counts cover public contributions; Hugging Face counts are repositories created; research data comes from OpenAlex.</p></section>')
        toc.append(("activity", "Activity"))
    labs_html = ""
    rel = [x for x in p["affiliations"] if x["lab"] and x["lab"] in labs_by_id]
    if rel:
        labs_html = '<section class="blk" id="labs"><h2>Labs</h2><div class="nb-grid">' + "".join(
            f'<a class="nb" href="/labs/{esc(x["lab"])}/">{logo_html(labs_by_id[x["lab"]], "logo sm")}<span><b>{esc(labs_by_id[x["lab"]]["name"])}</b><small>{esc(x.get("role") or "")}{(" · since " + str(x["since"])) if x.get("since") else ""}</small></span></a>' for x in rel) + "</div></section>"
        sections.append(labs_html)
        toc.append(("labs", "Labs"))
    srcs = "".join(ext(s, esc(s)) for s in p["sources"])
    sections.append(f'<section class="blk" id="sources"><h2>Sources</h2><div class="srcs">{srcs}</div><p class="fine">Compiled from public sources. Something wrong, or would you like this page changed or removed? Tell us on <a href="https://discord.gg/6JUezWZbAm">Discord</a> or open an issue on <a href="https://github.com/RenaissanceLabs-EU/labs-atlas/issues">GitHub</a> and we will act promptly.</p></section>')
    toc.append(("sources", "Sources"))
    toc_html = "".join(f'<a href="#{i}">{esc(t)}</a>' for i, t in toc)
    ld = {"@context": "https://schema.org", "@type": "Person", "name": p["name"] or p["display"], "description": p["bio"][:300],
          "sameAs": [u for u in ([f'https://github.com/{h["github"]}'] if h.get("github") else []) + ([f'https://huggingface.co/{h["huggingface"]}'] if h.get("huggingface") else []) + [h.get("scholar"), h.get("website"), h.get("linkedin")] if u]}
    if primary and primary.get("org"): ld["jobTitle"] = primary.get("role") or None
    extra = '<script type="application/ld+json">' + json.dumps(ld, ensure_ascii=False).replace("<", "\\u003c") + "</script>\n"
    handle_line = f'<span class="handle">@{esc(h.get("github") or h.get("huggingface"))}</span>' if p["kind"] == "handle" and (h.get("github") or h.get("huggingface")) else ""
    is_founder = bool(p.get("founder"))
    hero_cls = "lab-hero person-hero founder-hero" if is_founder else "lab-hero person-hero"
    founder_pill = '<span class="feat-pill">★ Founder · Renaissance Labs</span>' if is_founder else ""
    orrery_svg = (
        '<svg class="founder-orrery" viewBox="-260 -260 520 520" aria-hidden="true">'
        '<circle class="or-r" r="120"/><circle class="or-r dash" r="170"/><circle class="or-r faint" r="220"/>'
        '<g class="or-spin"><circle class="or-dot" cx="0" cy="-170" r="4"/><circle class="or-dot" cx="170" cy="0" r="3"/></g>'
        '</svg>'
    ) if is_founder else ""
    fstats = ""
    if is_founder:
        st = []
        if gh and gh.get("calendar"): st.append(("GitHub (12m)", f'{gh["calendar"]["total"]:,}'))
        if hf and hf.get("models"): st.append(("HF models", str(hf["models"])))
        if hf and hf.get("datasets"): st.append(("HF datasets", str(hf["datasets"])))
        st.append(("Doctorate", "PhD AI · KTH"))
        st.append(("Clinical", "Licensed Psychologist"))
        fstats = '<div class="wrap"><dl class="stats-strip">' + "".join(f'<div><dt>{esc(k)}</dt><dd>{esc(v)}</dd></div>' for k, v in st) + '</dl></div>'
    return head(f'{p["display"]} · Open Labs Atlas', p["bio"][:200], f'/people/{p["id"]}/', extra) + f"""<main id="main">
  <section class="{hero_cls}">
    {orrery_svg}
    <div class="wrap" style="padding-top:clamp(28px,5vh,56px);padding-bottom:clamp(24px,4vh,40px);position:relative;z-index:1">
      <p class="crumbs"><a href="/people/">People</a>{founder_pill}</p>
      <div class="id-row">{av}<p class="eyebrow">{" · ".join(sub) if sub else "Independent"}</p></div>
      <h1>{esc(p["display"])} {kind_badge}</h1>
      {handle_line}
      <p class="lede">{esc(p["bio"].split(". ")[0].rstrip(".") + ".")}</p>
      <div class="actions">{"".join(links)}</div>
    </div>
    {fstats}
  </section>
  <div class="wrap lab-layout">
    <nav class="toc" aria-label="On this page"><span class="eyebrow">On this page</span>{toc_html}</nav>
    <div class="lab-body">{"".join(sections)}</div>
  </div>
</main>
""" + foot()


def people_index(labs_by_id):
    cards = []
    def rank(x):
        if x.get("contributor"): return 2
        return 0 if (x.get("enriched") or not x.get("auto")) else 1
    for p in sorted(PEOPLE.values(), key=lambda x: (rank(x), x["display"].lower())):
        a = (p["activity"] or {})
        aff = next((x for x in p["affiliations"] if x["current"]), p["affiliations"][0] if p["affiliations"] else None)
        lab = labs_by_id.get(aff["lab"]) if aff and aff["lab"] else None
        where = (lab["name"] if lab else (aff["org"] if aff else "")) or ""
        role = (aff or {}).get("role") or ""
        kind = "handle" if p["kind"] == "handle" else "independent" if p["independent"] else "contributor" if p.get("contributor") else "lab"
        av = f'<span class="logo sm"><img src="/assets/people/{esc(p["id"])}.png" alt="" width="46" height="46" loading="lazy"></span>' if p["avatar"] else f'<span class="logo sm mono" style="--h:{sum(ord(c) for c in p["display"]) % 40 + 28}" aria-hidden="true">{esc(monogram(p["display"]))}</span>'
        spark = spark_svg(p)
        hay = " ".join([p["display"], p["name"] or "", where, role, p["bio"], " ".join(p["known_for"])]).lower()
        where_html = (f'<a class="lablink" href="/labs/{esc(lab["id"])}/">{esc(lab["name"])}</a>' if lab else esc(where or "Independent"))
        cards.append(f'<article class="card pcard" data-kind="{kind}" data-search="{esc(hay)}"><span class="card-top">{av}<span class="loc">{where_html}<br>{esc(role)[:60]}</span></span><h3><a class="stretch" href="/people/{esc(p["id"])}/">{esc(p["display"])}</a></h3><p>{esc(p["bio"])}</p>{spark}</article>')
    n = len(PEOPLE)
    return head("People · Open Labs Atlas", f"{n} people behind open AI: founders, researchers, maintainers and independent builders, with their public GitHub, Hugging Face and research activity.", "/people/") + f"""<main id="main">
  <section class="intro" style="padding-bottom:20px">
    <p class="eyebrow">People</p>
    <h1>The people building the open frontier of intelligence.</h1>
    <p class="lede">Founders, researchers, maintainers and independent builders, with what they have shipped in public.</p>
  </section>
  <div class="toolbar"><div class="wrap">
    <div class="search"><input id="pq" type="search" placeholder="Search people, labs, topics" aria-label="Search people"></div>
    <div class="chips" role="group" aria-label="Group">
      <button class="chip" data-pk="all" aria-pressed="true">All</button><button class="chip" data-pk="lab" aria-pressed="false">Leaders and researchers</button><button class="chip" data-pk="contributor" aria-pressed="false">Contributors</button><button class="chip" data-pk="independent" aria-pressed="false">Independent</button><button class="chip" data-pk="handle" aria-pressed="false">Handles</button>
    </div>
    <span class="count" id="pcount">{n} people</span>
  </div></div>
  <section class="list wrap"><div class="grid" id="pgrid">{"".join(cards)}</div><p class="empty" id="pempty" hidden>No one matches.</p><p style="text-align:center;margin-top:28px"><button class="btn ghost" id="pmore" type="button" hidden>Show more people</button></p></section>
</main>
""" + foot()


def write(path, text):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def main():
    labs, skipped = load()
    if not labs:
        print("no labs found in data/regions/*.json"); sys.exit(1)
    relationships = Relationships(labs)
    stack = Stack(relationships, logo_html)
    shutil.rmtree("labs", ignore_errors=True)
    shutil.rmtree("people", ignore_errors=True)
    LAB_NAMES_BY_ID.clear(); LAB_NAMES_BY_ID.update({l["id"]: l["name"] for l in labs})
    load_people(labs)
    # labs that share (almost) the same city point get a small ring offset for the map only (mlat/mlon)
    import collections
    groups = collections.defaultdict(list)
    for l in labs:
        groups[(round(l["lat"], 2), round(l["lon"], 2))].append(l)
    for g in groups.values():
        if len(g) < 2: continue
        g.sort(key=lambda x: x["id"])
        r = min(0.3, 0.04 * math.sqrt(len(g)))
        for i, l in enumerate(g):
            ang = 2 * math.pi * i / len(g) - math.pi / 2
            l["mlat"] = round(l["lat"] + r * math.sin(ang), 5)
            l["mlon"] = round(l["lon"] + r * math.cos(ang) / max(0.2, math.cos(math.radians(l["lat"]))), 5)
    for l in labs:
        l["logo"] = os.path.exists(f"assets/logos/{l['id']}.png")
        l["lic"], l["fresh"], l["hf_stats"] = lab_openness(l["id"])
    global DATA_VER
    write("data/labs.json", json.dumps({"generated": TODAY, "count": len(labs), "labs": labs}, ensure_ascii=False, indent=1))
    DATA_VER = asset_ver("data/labs.json")
    cols = ["id", "name", "type", "founded", "country", "city", "region", "lat", "lon", "website", "huggingface", "github", "x", "discord", "linkedin", "contact_email", "summary", "focus", "openness",
            "weights_licences", "code_licences", "data_licences", "activity_status", "last_activity",
            "hf_models", "hf_datasets", "hf_downloads_30d", "hf_downloads_all_time", "hf_likes"]
    def derived(l):
        lic, f, hfs = l.get("lic") or {}, l.get("fresh") or {}, l.get("hf_stats") or {}
        pick = lambda k: (f'{(lic.get(k) or {}).get("status") or ""}: ' + ", ".join(c["name"] for c in (lic.get(k) or {}).get("chips", []))) if lic.get(k) else ""
        return {
            "weights_licences": pick("weights"), "code_licences": pick("code"), "data_licences": pick("data"),
            "activity_status": f.get("status", ""), "last_activity": f.get("last_activity", ""),
            "hf_models": hfs.get("models", ""), "hf_datasets": hfs.get("datasets", ""),
            "hf_downloads_30d": hfs.get("total_downloads_30d", ""), "hf_downloads_all_time": hfs.get("total_downloads_all_time", ""),
            "hf_likes": hfs.get("total_likes", ""),
        }
    with open("labs.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for l in labs:
            dv = derived(l)
            w.writerow([("; ".join(l[c]) if c == "focus" else (dv[c] if c in dv else l[c])) for c in cols])
    write("index.html", index_page(labs))
    write("impact/index.html", impact_page(labs))
    stack_js = f'<script defer src="/assets/stack.js?v={asset_ver("assets/stack.js")}"></script>'
    write("stack/index.html", head("Open Research Stack · Open Labs Atlas",
          "Explore training tools and datasets with evidence from lab repositories, papers and model cards.",
          "/stack/", REUSE_CSS + stack_js) + stack.directory() + foot())
    connection_js = f'<script defer src="/assets/reuse-graph.js?v={asset_ver("assets/reuse-graph.js")}"></script>'
    connection_js += f'<script defer src="/assets/connections.js?v={asset_ver("assets/connections.js")}"></script>'
    write("connections/index.html", head("Research connections · Open Labs Atlas",
          "Explore documented examples of how AI labs reuse models, data and software.",
          "/connections/", REUSE_CSS + connection_js) + relationships.directory() + foot())
    write("about/index.html", about_page(labs))
    write("community/index.html", community_page(labs))
    write("map/index.html", map_page(labs))
    labs_by_id = {l["id"]: l for l in labs}
    if PEOPLE:
        write("people/index.html", people_index(labs_by_id))
        for p in PEOPLE.values():
            write(f"people/{p['id']}/index.html", person_page(p, labs_by_id))
    for l in labs:
        write(f"labs/{l['id']}/index.html", lab_page(l, labs, relationships, stack))
    urls = ["/", "/map/", "/stack/", "/connections/", "/impact/", "/community/", "/about/", "/privacy/"] + (["/people/"] + [f"/people/{i}/" for i in PEOPLE] if PEOPLE else []) + [f"/labs/{l['id']}/" for l in labs]
    write("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' +
          "".join(f"<url><loc>{SITE}{u}</loc><lastmod>{TODAY}</lastmod></url>\n" for u in urls) + "</urlset>\n")
    write("robots.txt", f"User-agent: *\nAllow: /\nSitemap: {SITE}/sitemap.xml\n")
    write("llms.txt", "# Open Labs Atlas\n\n> Directory of independent AI labs committed to open source, by Renaissance Labs.\n\n" +
          "".join(f"- [{l['name']}]({SITE}/labs/{l['id']}/): {(l['tagline'] or l['summary'])[:140]}\n" for l in labs))
    write("CNAME", DOMAIN)
    write("_headers", "/*\n  X-Content-Type-Options: nosniff\n  Referrer-Policy: strict-origin-when-cross-origin\n  Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; base-uri 'self'; form-action 'none'; frame-ancestors 'none'\n")
    print(f"built {len(labs)} labs; skipped {len(skipped)}")
    for n, why in skipped:
        print("  skipped:", n, "-", why)


if __name__ == "__main__":
    main()
