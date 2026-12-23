"""Checks company job boards and public GitHub lists, pushes new SWE intern roles to your phone (ntfy)."""
import concurrent.futures as cf
import datetime as dt
import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent
STATE = HERE / "state.json"
RAW = "https://raw.githubusercontent.com/"
# In order of preference: when several lists have a role, the alert uses the first one's link.
LISTS = {
    "zshah101": RAW + "zshah101/Automated-List-Of-Summer-2027-and-Fall-2026-Tech-Internships/HEAD/docs/api/jobs.json",
    "zapply": RAW + "zapplyjobs/Internships-2027/HEAD/README.md",
    "Simplify": RAW + "SimplifyJobs/Summer2027-Internships/dev/.github/scripts/listings.json",
    "speedyapply": RAW + "speedyapply/2027-SWE-College-Jobs/HEAD/README.md",
    "vanshb03": RAW + "vanshb03/Summer2027-Internships/dev/.github/scripts/listings.json",
}
MAX_LIST_AGE_DAYS = 2   # a list role older than this is not "just posted"
MAX_PUSHES = 10         # beyond this, the rest go in one combined push

INTERN = re.compile(r"\bintern(ship)?s?\b", re.I)
SOFTWARE = re.compile(
    r"software|\bsde\b|\bswe\b|back.?end|front.?end|full.?stack|platform engineer|infrastructure engineer"
    r"|cloud|devops|\bsre\b|site reliability|data engineer|web develop", re.I)
EXCLUDE = re.compile(
    r"ph\.?d|\bmaster\W?s?\b|\bm\.?s\.?/|\bgraduate\b|\bgrad\b|\bmba\b|research|scientist|machine learning|\bml\b"
    r"|deep learning|computer vision|perception|embedded|firmware|hardware|\bios\b|android|\bmobile\b|\bgame"
    r"|graphics|fpga|compiler|\bgpu\b|kernel|product manage|\bsales\b|marketing|new grad|full.?time", re.I)
OTHER_TERM = re.compile(r"\b(fall|autumn|winter|spring)\b", re.I)
# Where to look: about 25 miles from Irvine or San Jose (urgent), plus the SF and LA areas and remote US roles (high priority).
# Cities that share a name with one in another state need ", CA" or "California" after them.
CA = r",? (?:ca\b|california)"
NEAR = {
    "Irvine area": re.compile(
        r"irvine|costa mesa|newport beach|santa ana|tustin|anaheim|fullerton|\bbrea\b|huntington beach|fountain valley"
        r"|garden grove|lake forest|foothill ranch|aliso viejo|laguna|mission viejo|san clemente|san juan capistrano"
        r"|rancho santa margarita|ladera ranch|orange county|yorba linda|placentia|buena park|los alamitos|seal beach"
        r"|long beach|signal hill|la habra|la palma|dana point|cerritos|la mirada|santa fe springs|chino|diamond bar"
        r"|city of industry|\b(?:orange|cypress|westminster|stanton|corona|lakewood|norwalk|whittier|downey|walnut)" + CA, re.I),
    "San Jose area": re.compile(
        r"san jos[e\u00e9]|santa clara|sunnyvale|mountain view|palo alto|cupertino|milpitas|los gatos|los altos|menlo park"
        r"|redwood city|san carlos|fremont|morgan hill|foster city|scotts valley|santa cruz|silicon valley|hayward"
        r"|pleasanton|livermore|\b(?:campbell|saratoga|newark|belmont|union city|dublin)" + CA, re.I),
}
WIDER = {
    "SF area": re.compile(
        r"san francisco|^SF$|bay area|san mateo|burlingame|san bruno|millbrae|daly city|oakland|berkeley|emeryville"
        r"|san leandro|\b(?:brisbane|alameda)" + CA, re.I),
    "LA area": re.compile(
        r"los angeles|^LA$|el segundo|hawthorne|torrance|culver city|santa monica|playa vista|pasadena|burbank|glendale"
        r"|manhattan beach|redondo beach|gardena|inglewood|marina del rey|sherman oaks|woodland hills|west hollywood"
        r"|pomona|\b(?:venice|carson|compton)" + CA, re.I),
    "Remote": re.compile(
        r"^(?=.*remote)(?:remote|in|us|u\.s\.|usa|united states(?: of america)?|california|ca|anywhere|nationwide|[\s,.()/|-])+$", re.I),
}
OTHER_STATE = re.compile(
    r",\s*(A[LKZR]|C[OT]|D[CE]|FL|GA|HI|I[DLNA]|K[SY]|M[EDAINSOT]|N[EVHJMYCD]|O[HKR]|PA|RI|S[CD]|T[NX]|UT|V[TA]|W[AVIY])\b"
    r"|(?i:texas|new jersey|nebraska|new hampshire|ohio|florida|arizona|virginia|utah|mississippi|new york|canada|costa rica|mexico|australia)")


def wanted(title, location):
    if not (INTERN.search(title) and SOFTWARE.search(title)) or EXCLUDE.search(re.sub(r"bachelor\W?s?\s*(&|and|or|/)\s*master\W?s?", "", title, flags=re.I)):
        return False
    if OTHER_TERM.search(title) and not re.search(r"summer", title, re.I):
        return False
    years = re.findall(r"\b20[2-3]\d\b", title)
    if years and "2027" not in years:
        return False
    return region(location) is not None


def region(location):
    """(area, push priority) for the closest listed place, or None if none of them count."""
    places = [p.strip() for p in location.split("; ") if p.strip() and not OTHER_STATE.search(p)]
    for areas, priority in ((NEAR, 5), (WIDER, 4)):
        for area, pattern in areas.items():
            if any(pattern.search(p) for p in places):
                return area, priority
    return None


def get(url, text=False):
    req = urllib.request.Request(url, headers={"User-Agent": "internship-watcher (personal, low volume)"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read().decode("utf-8", "replace") if text else json.load(r)


def when(value):
    """Epoch seconds from epoch s, epoch ms or ISO text; None if unknown."""
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return value / 1000 if value > 1e11 else value
    try:
        return dt.datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def role(rid, company, title, places, url, posted):
    places = [p.strip() for p in places if p and p.strip()]
    return {"id": str(rid), "company": company, "title": title.strip(), "location": "; ".join(dict.fromkeys(places)),
            "url": url, "posted": when(posted)}


def greenhouse(slug, name):
    return [role(j["id"], name, j["title"], [(j.get("location") or {}).get("name")], j["absolute_url"], j.get("first_published"))
            for j in get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs")["jobs"]]


def lever(slug, name):
    out = []
    for j in get(f"https://api.lever.co/v0/postings/{slug}?mode=json"):
        c = j.get("categories") or {}
        out.append(role(j["id"], name, j["text"], c.get("allLocations") or [c.get("location")], j["hostedUrl"], j.get("createdAt")))
    return out


def ashby(slug, name):
    return [role(j["id"], name, j["title"], [j.get("location")] + [s.get("location") for s in j.get("secondaryLocations") or []],
                 j["jobUrl"], j.get("publishedAt"))
            for j in get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}")["jobs"] if j.get("isListed", True)]


def github_list(name, url):
    out = []
    for j in get(url):
        summer = "Summer 2027" in j["terms"] if j.get("terms") else j.get("season") == "Summer"
        degrees = j.get("degrees") or []
        if j.get("active") and j.get("is_visible", True) and summer and (not degrees or "Bachelor's" in degrees):
            title = j["title"]
            if not INTERN.search(title) and not re.search(r"\bco-?op\b", title, re.I):
                title += " Intern"
            out.append(role(j["id"], j["company_name"], title, j.get("locations") or [], j["url"], j.get("date_posted")))
    return out


def zshah_list(name, url):
    return [role(j["id"], j["company"], j["title"], (j.get("location") or "").split("; "), j["url"],
                 j["posted_at"] if j.get("posted_at_source") == "exact" else j.get("first_seen_at"))
            for j in get(url)["jobs"] if "Summer 2027" in (j.get("season") or "")]


def markdown_list(name, url):
    """README tables: company | title | location | ... with an age like 12m, 9h or 3d and an apply link."""
    out = []
    for line in get(url, text=True).splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        links = re.findall(r'(?:href="|\]\()(https?://[^")\s]+)', line)
        age = next((m for m in (re.fullmatch(r"(\d+)(m|h|d|mo)", c) for c in cells[3:]) if m), None)
        if len(cells) < 5 or not links or not age:
            continue
        seconds = int(age[1]) * {"m": 60, "h": 3600, "d": 86400, "mo": 2592000}[age[2]]
        title = html.unescape(cells[1])
        if name == "speedyapply" and not INTERN.search(title) and not re.search(r"\bco-?op\b", title, re.I):
            title += " Intern"
        out.append(role(links[-1], html.unescape(re.sub(r"<[^>]+>|\*", "", cells[0])).strip(), title, [cells[2]], links[-1],
                        time.time() - seconds))
    return out


LIST_FETCH = {"zshah101": zshah_list, "zapply": markdown_list, "speedyapply": markdown_list,
              "Simplify": github_list, "vanshb03": github_list}
FETCH = {"greenhouse": greenhouse, "lever": lever, "ashby": ashby}


def fingerprints(r):
    """Same job from a board and a list should only alert once."""
    company = re.sub(r"\b(inc|llc|corp|corporation|technologies|the|co)\b|[^a-z0-9]", "", r["company"].lower())
    noise = {"summer", "2027", "intern", "interns", "internship", "program", "engineer", "engineering", "the", "of", "a"}
    words = " ".join(sorted(set(re.findall(r"[a-z0-9+#]+", r["title"].lower())) - noise))
    keys = {f"t:{company}:{words}"}
    m = re.search(r"(?:jobs/|jid=)(\d{6,})|([0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12})", r["url"])
    if m:
        keys.add("j:" + (m[1] or m[2]))
    link = urllib.parse.urlsplit(r["url"])
    query = "&".join(q for q in link.query.split("&") if q and not re.match(r"utm_|ref=|source=|embed=|gh_src=|oga=", q, re.I))
    path = re.sub(r"/(apply|application)$", "", re.sub(r"/[a-z]{2}-[a-z]{2}(?=/)", "", link.path.lower().rstrip("/")))
    keys.add(f"u:{link.netloc.lower().removeprefix('www.')}{path}?{query}")
    if "myworkdayjobs" in link.netloc:      # same requisition, whatever the rest of the link looks like
        req = re.search(r"_([a-z]*-?\d{4,})(-\d+)?$", path)
        if req:
            keys.add(f"w:{link.netloc.split('.')[0].lower()}:{req[1]}")
    return keys


def ago(posted):
    if not posted:
        return "just found"
    mins = max(0, (time.time() - posted) / 60)
    return f"posted {mins:.0f} min ago" if mins < 90 else f"posted {mins/60:.0f}h ago" if mins < 2880 else f"posted {mins/1440:.0f}d ago"


def push(title, message, url=None, priority=3):
    topic = os.environ.get("NTFY_TOPIC")
    if not topic:
        print("[no NTFY_TOPIC, not sent]", title, "|", message)
        return
    body = {"topic": topic, "title": title, "message": message, "priority": priority}
    if url:
        body["click"] = url
    req = urllib.request.Request("https://ntfy.sh", json.dumps(body).encode(), {"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=20).close()


def main():
    if "--test" in sys.argv:
        push("Internship watcher works", "You'll get new roles here.", priority=4)
        return 0
    boards = json.loads((HERE / "boards.json").read_text())
    state = json.loads(STATE.read_text()) if STATE.exists() else {"started": [], "seen": []}
    started, seen = set(state["started"]), set(state["seen"])
    before = (len(started), len(seen))

    jobs = {f"{b['ats']}:{b['slug']}": (FETCH[b["ats"]], b["slug"], b["name"]) for b in boards}
    jobs.update({f"list:{n}": (LIST_FETCH[n], n, u) for n, u in LISTS.items()})
    results, failed = {}, {}
    with cf.ThreadPoolExecutor(20) as pool:
        futures = {pool.submit(f, a, b): key for key, (f, a, b) in jobs.items()}
        for fut in cf.as_completed(futures):
            try:
                found = fut.result()
                if not found and futures[fut].startswith("list:"):
                    raise ValueError("no roles parsed, the list's format may have changed")
                results[futures[fut]] = found
            except Exception as e:
                failed[futures[fut]] = f"{type(e).__name__}: {e}"

    new, order = [], list(LISTS)
    # Boards before lists, so the alert links straight to the company.
    for key in sorted(results, key=lambda k: (order.index(k[5:]) if k.startswith("list:") else -1, k)):
        first_time = key not in started
        for r in results[key]:
            if not wanted(r["title"], r["location"]):
                continue
            keys = fingerprints(r)
            too_old = key.startswith("list:") and (not r["posted"] or time.time() - r["posted"] > MAX_LIST_AGE_DAYS * 86400)
            # On a company's own board a new job id is a new opening, even if the title was used before.
            job_id = {k for k in keys if k.startswith("j:")}
            known = (job_id if job_id and not key.startswith("list:") else keys) & seen
            twin = next((k for _, k in new if k & keys), None)
            if first_time or too_old or known:
                seen |= keys      # first look at a source only records what is already there
            elif twin is not None:
                twin |= keys      # same role in another city or on a list: one alert covers both
            else:
                new.append((r, keys))
        started.add(key)

    new.sort(key=lambda x: (-region(x[0]["location"])[1], -(x[0]["posted"] or 0)))
    send_errors = 0
    for r, keys in new[:MAX_PUSHES]:
        area, priority = region(r["location"])
        try:
            push(f"{r['company']}: {r['title']}"[:200], f"{area} | {r['location'][:200]} | {ago(r['posted'])}",
                 r["url"], priority)
            seen |= keys
        except Exception as e:    # stays unseen, so the next run retries it
            send_errors += 1
            print("push failed:", e)
    rest = new[MAX_PUSHES:]
    if rest:
        try:
            push(f"{len(rest)} more new roles", "\n".join(f"{r['company']}: {r['title']} {r['url']}" for r, _ in rest)[:3500])
            for _, keys in rest:
                seen |= keys
        except Exception as e:
            send_errors += 1
            print("push failed:", e)

    if (len(started), len(seen)) != before:
        STATE.write_text(json.dumps({"started": sorted(started), "seen": sorted(seen)}, indent=0) + "\n")
    print(f"checked {len(results)}/{len(jobs)} sources, {len(new)} new roles")
    for k, v in sorted(failed.items()):
        print("  could not read", k, v)
    lists_down = sum(k.startswith("list:") for k in failed)
    # A red run makes GitHub email you, so it can't break silently.
    return 1 if send_errors or len(failed) > len(jobs) / 3 or lists_down >= 2 else 0


if __name__ == "__main__":
    sys.exit(main())
