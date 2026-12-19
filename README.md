# ats-job-feeds

Read **every open job from a company's career site** through the public feeds that applicant tracking systems
(ATS) publish themselves. One small Python file, one schema, no API keys, no HTML scraping.

| ATS | Board example | Feed used |
|---|---|---|
| Greenhouse | `boards.greenhouse.io/airbnb` | Job Board API |
| Lever | `jobs.lever.co/palantir` | Postings API (US and EU hosts) |
| Ashby | `jobs.ashbyhq.com/notion` | Posting API, incl. salary summary |
| Workable | `apply.workable.com/huggingface` | Widget API |
| SmartRecruiters | `careers.smartrecruiters.com/BoschGroup` | Posting API |
| Recruitee | `bunq.recruitee.com` | Offers API |
| Personio | `personio.jobs.personio.de` | XML feed |
| Teamtailor | `nofence.teamtailor.com` or a custom domain | jobs.rss |

## Install
```
pip install requests
curl -O https://raw.githubusercontent.com/CodePlaysItself/ats-job-feeds/main/atsfeeds.py
```

## Use
```python
import atsfeeds

jobs = atsfeeds.fetch("greenhouse", "airbnb")      # list of dicts, same keys for every ATS
print(len(jobs), jobs[0]["title"], jobs[0]["location"], jobs[0]["url"])

atsfeeds.detect("https://www.notion.com/careers")   # -> [('ashby', 'notion')]
```
Command line, from a website or careers page (prints JSON lines):
```
python atsfeeds.py https://www.notion.com/careers
python atsfeeds.py lever palantir
```
Every job has: `ats`, `board`, `id`, `title`, `company`, `location`, `remote`, `department`, `posted_at`, `url`,
`description` (plain text; SmartRecruiters lists have no description, see the guide).

Tested on 19 December 2026 against Airbnb (189 jobs), Palantir (315), Notion (173), Hugging Face (5),
Bosch (1,000 of 5,000+, limit configurable), bunq (20), Personio (73) and Nofence (9).

## Guides
Step-by-step notes on each feed, its fields and its pitfalls (EU Lever host, escaped Greenhouse HTML, Teamtailor
namespaces, …): [codeplaysitself.github.io/datafjord/guides](https://codeplaysitself.github.io/datafjord/guides/)

## Need more than one company at a time?
`detect()` only reads the page and its careers links. For the hard cases (boards that are only found by trying the
company name on each ATS and verifying the domain), country codes, salary extraction, and a **daily searchable
index of 8,000+ company boards**, see the hosted version:
[Career Site Jobs Scraper on Apify](https://apify.com/datafjord/career-site-jobs-scraper) and
[Remote Jobs Scraper](https://apify.com/datafjord/remote-jobs-scraper).

## Be a good citizen
These feeds are public so that jobs can be shown elsewhere. Cache results, add delays when you loop over many
companies, and link back to the original job posting.

MIT licensed.
