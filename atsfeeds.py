"""ats-job-feeds: read open jobs from company career sites through the public feeds their ATS publishes.

Supports Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Recruitee, Personio and Teamtailor.
No API keys, no scraping of HTML pages, one small dependency (requests).

    >>> import atsfeeds
    >>> jobs = atsfeeds.fetch("greenhouse", "airbnb")
    >>> atsfeeds.detect("https://www.notion.com/careers")
    [('ashby', 'notion')]

Command line:  python atsfeeds.py stripe.com     (detects the board, prints the jobs as JSON lines)
"""
from __future__ import annotations

import html
import json
import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

import requests

__version__ = "0.1.0"
UA = "ats-job-feeds/0.1 (+https://github.com/CodePlaysItself/ats-job-feeds)"
TIMEOUT = 30

PATTERNS = {
    "greenhouse": r"(?:boards|job-boards)\.greenhouse\.io/(?:embed/job_board\?for=)?([A-Za-z0-9_-]+)",
    "lever": r"jobs(?:\.eu)?\.lever\.co/([A-Za-z0-9_.-]+)",
    "ashby": r"jobs\.ashbyhq\.com/([A-Za-z0-9_.%-]+)",
    "workable": r"apply\.workable\.com/([A-Za-z0-9_-]+)",
    "smartrecruiters": r"(?:careers|jobs)\.smartrecruiters\.com/([A-Za-z0-9_-]+)",
    "recruitee": r"([A-Za-z0-9-]+)\.recruitee\.com",
    "personio": r"([A-Za-z0-9-]+)\.jobs\.personio\.(?:de|com)",
    "teamtailor": r"([A-Za-z0-9-]+\.teamtailor\.com)",
}
NOT_BOARDS = {"www", "app", "api", "assets", "cdn", "embed", "jobs", "job", "careers", "help", "support", "boards",
              "widget", "static", "v1", "j", "posting-api"}


def _get(url: str, **params) -> requests.Response:
    r = requests.get(url, params=params or None, timeout=TIMEOUT, headers={"User-Agent": UA})
    r.raise_for_status()
    return r


def _text(raw: str | None) -> str | None:
    if not raw:
        return None
    t = re.sub(r"<(br|/p|/li|/h\d)[^>]*>", "\n", html.unescape(raw), flags=re.I)
    t = re.sub(r"<[^>]+>", "", t)
    return re.sub(r"\n\s*\n+", "\n\n", html.unescape(t)).strip() or None


def _iso(v) -> str | None:
    if v in (None, ""):
        return None
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(v / 1000, timezone.utc).isoformat()
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00").replace(" UTC", "+00:00")).isoformat()
    except ValueError:
        try:
            return datetime.strptime(str(v), "%a, %d %b %Y %H:%M:%S %z").isoformat()
        except ValueError:
            return str(v)


def _job(ats, board, **kw) -> dict:
    base = {"ats": ats, "board": board, "id": None, "title": None, "company": None, "location": None,
            "remote": None, "department": None, "posted_at": None, "url": None, "description": None}
    base.update(kw)
    return base


def greenhouse(token: str) -> list[dict]:
    jobs = _get(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs", content="true").json()["jobs"]
    return [_job("greenhouse", token, id=str(j["id"]), title=j["title"], company=j.get("company_name"),
                 location=(j.get("location") or {}).get("name"),
                 department=", ".join(d["name"] for d in j.get("departments") or []) or None,
                 posted_at=_iso(j.get("first_published")), url=j.get("absolute_url"), description=_text(j.get("content")))
            for j in jobs]


def lever(company: str) -> list[dict]:
    data = []
    for host in ("api.lever.co", "api.eu.lever.co"):  # EU-hosted accounts live on a separate host
        r = requests.get(f"https://{host}/v0/postings/{company}", params={"mode": "json"}, timeout=TIMEOUT,
                         headers={"User-Agent": UA})
        if r.ok and r.json():
            data = r.json()
            break
    out = []
    for j in data:
        cat = j.get("categories") or {}
        body = (j.get("description") or "") + "".join(f"<h3>{l.get('text', '')}</h3>{l.get('content', '')}" for l in j.get("lists") or []) + (j.get("additional") or "")
        out.append(_job("lever", company, id=j["id"], title=j.get("text"), company=company, location=cat.get("location"),
                        remote=(j.get("workplaceType") == "remote") if j.get("workplaceType") else None,
                        department=cat.get("team") or cat.get("department"), posted_at=_iso(j.get("createdAt")),
                        url=j.get("hostedUrl"), description=_text(body)))
    return out


def ashby(board: str) -> list[dict]:
    jobs = _get(f"https://api.ashbyhq.com/posting-api/job-board/{board}", includeCompensation="true").json()["jobs"]
    return [_job("ashby", board, id=j["id"], title=j["title"], company=board, location=j.get("location"),
                 remote=bool(j.get("isRemote")), department=j.get("department"), posted_at=_iso(j.get("publishedAt")),
                 url=j.get("jobUrl"), description=j.get("descriptionPlain") or _text(j.get("descriptionHtml")),
                 salary=(j.get("compensation") or {}).get("compensationTierSummary"))
            for j in jobs if j.get("isListed") is not False]


def workable(account: str) -> list[dict]:
    d = _get(f"https://apply.workable.com/api/v1/widget/accounts/{account}", details="true").json()
    return [_job("workable", account, id=j.get("shortcode"), title=j.get("title"), company=d.get("name"),
                 location=", ".join(x for x in (j.get("city"), j.get("country")) if x) or None,
                 remote=bool(j.get("telecommuting")), department=j.get("department") or None,
                 posted_at=_iso(j.get("published_on") or j.get("created_at")), url=j.get("url"),
                 description=_text(j.get("description")))
            for j in d.get("jobs", [])]


def smartrecruiters(company: str, limit: int = 1000) -> list[dict]:
    """List only (no descriptions; fetch /postings/{id} for the full ad)."""
    out, offset = [], 0
    while offset < limit:
        d = _get(f"https://api.smartrecruiters.com/v1/companies/{company}/postings", limit=100, offset=offset).json()
        page = d.get("content") or []
        for j in page:
            loc = j.get("location") or {}
            out.append(_job("smartrecruiters", company, id=j["id"], title=j.get("name"),
                            company=(j.get("company") or {}).get("name"), location=loc.get("fullLocation"),
                            remote=loc.get("remote"), department=(j.get("department") or {}).get("label"),
                            posted_at=_iso(j.get("releasedDate")),
                            url=f"https://jobs.smartrecruiters.com/{company}/{j['id']}"))
        offset += len(page)
        if not page or offset >= (d.get("totalFound") or 0):
            break
    return out


def recruitee(company: str) -> list[dict]:
    offers = _get(f"https://{company}.recruitee.com/api/offers/").json()["offers"]
    return [_job("recruitee", company, id=str(j["id"]), title=j.get("title"), company=j.get("company_name"),
                 location=j.get("location"), remote=j.get("remote"), department=j.get("department"),
                 posted_at=_iso(j.get("published_at")), url=j.get("careers_url"),
                 description=_text((j.get("description") or "") + (j.get("requirements") or "")))
            for j in offers]


def personio(company: str) -> list[dict]:
    r = None
    for tld in ("de", "com"):
        r = requests.get(f"https://{company}.jobs.personio.{tld}/xml", params={"language": "en"}, timeout=TIMEOUT,
                         headers={"User-Agent": UA})
        if r.ok and "<position>" in r.text:
            break
    if r is None or not r.ok:
        return []
    out = []
    for p in ET.fromstring(r.content).findall("position"):
        body = "".join(f"<h3>{d.findtext('name') or ''}</h3>{d.findtext('value') or ''}" for d in p.findall("jobDescriptions/jobDescription"))
        out.append(_job("personio", company, id=p.findtext("id"), title=p.findtext("name"),
                        company=p.findtext("subcompany") or company, location=p.findtext("office"),
                        department=p.findtext("department"), posted_at=_iso(p.findtext("createdAt")),
                        url=f"https://{company}.jobs.personio.de/job/{p.findtext('id')}", description=_text(body)))
    return out


def teamtailor(site: str) -> list[dict]:
    """site: company.teamtailor.com or the company's own career domain running Teamtailor."""
    host = site if "." in site else f"{site}.teamtailor.com"
    root = ET.fromstring(_get(f"https://{host}/jobs.rss").content)
    ns = {"tt": "https://teamtailor.com/locations"}
    company = root.findtext("channel/title")
    out = []
    for it in root.iter("item"):
        cities = [l.findtext("tt:city", namespaces=ns) for l in it.findall(".//tt:location", ns)]
        remote = it.findtext("remoteStatus") or it.findtext("tt:remoteStatus", namespaces=ns)
        out.append(_job("teamtailor", host, id=it.findtext("guid") or it.findtext("link"), title=it.findtext("title"),
                        company=company, location=", ".join(c for c in cities if c) or None,
                        remote=("remote" in remote.lower()) if remote else None,
                        department=it.findtext("tt:department", namespaces=ns), posted_at=_iso(it.findtext("pubDate")),
                        url=it.findtext("link"), description=_text(it.findtext("description"))))
    return out


FETCHERS = {"greenhouse": greenhouse, "lever": lever, "ashby": ashby, "workable": workable,
            "smartrecruiters": smartrecruiters, "recruitee": recruitee, "personio": personio, "teamtailor": teamtailor}


def fetch(ats: str, board: str) -> list[dict]:
    """All open jobs on one board, in one schema."""
    return FETCHERS[ats.lower()](board)


def detect(url: str) -> list[tuple[str, str]]:
    """Find (ats, board) pairs linked from a careers page. Follows one level of 'careers'/'jobs' links."""
    if not re.match(r"^https?://", url):
        url = "https://" + url
    seen, found = set(), []

    def scan(u: str) -> str:
        try:
            r = requests.get(u, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
        except requests.RequestException:
            return ""
        text = r.url + " " + r.text
        for ats, pat in PATTERNS.items():
            for b in re.findall(pat, text, re.I):
                b = b.strip("/").split("?")[0]
                if b.lower().split(".")[0] not in NOT_BOARDS and (ats, b.lower()) not in seen:
                    seen.add((ats, b.lower()))
                    found.append((ats, b))
        if not found and "teamtailor" in r.text.lower():
            rss = requests.get(r.url.rstrip("/") + "/jobs.rss", timeout=15)
            if rss.ok and "<rss" in rss.text[:500]:
                found.append(("teamtailor", re.sub(r"^https?://", "", r.url).split("/")[0]))
        return r.text

    page = scan(url)
    if not found:
        links = re.findall(r'href=["\']([^"\'#]+)["\']', page)
        for href in [h for h in links if re.search(r"career|jobs?\b|join|hiring|karriere|jobb", h, re.I)][:8]:
            scan(requests.compat.urljoin(url, href))
            if found:
                break
    return found


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("usage: python atsfeeds.py <website-or-careers-url> | <ats> <board>")
    boards = [(sys.argv[1], sys.argv[2])] if len(sys.argv) > 2 else detect(sys.argv[1])
    if not boards:
        sys.exit("No supported job board found on that page.")
    for ats, board in boards:
        for job in fetch(ats, board):
            print(json.dumps(job, ensure_ascii=False))
