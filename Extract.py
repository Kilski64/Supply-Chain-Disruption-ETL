import csv
import hashlib
import json
import os
import time
import urllib.request
from datetime import datetime, timezone

import feedparser

# Config

infile_csv = r"csv\suppliers_with_rss.csv"
outfile_jsonl = r"csv\feed_events.jsonl"

REQUEST_TIMEOUT = 15        # seconds per feed fetch
DELAY_BETWEEN_REQUESTS = 1  # seconds
USER_AGENT = "Mozilla/5.0 (compatible; ETL-Project yeyebe6500@hutdot.com)"


# Helpers

def make_event_id(company_name, link):
    raw = f"{company_name.strip().lower()}|{link.strip()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def load_existing_event_ids(path):
    seen = set()
    if not os.path.exists(path):
        return seen
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
                seen.add(record.get("event_id", ""))
            except json.JSONDecodeError:
                continue
    return seen


def normalize_published(entry):
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if parsed:
        dt = datetime.fromtimestamp(time.mktime(parsed), tz=timezone.utc)
        return dt.isoformat()
    return entry.get("published", "") or entry.get("updated", "")


def fetch_feed(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
        raw = resp.read()
    return feedparser.parse(raw)


# Main

def main():
    seen_ids = load_existing_event_ids(outfile_jsonl)

    with open(infile_csv, "r", newline="", encoding="utf-8-sig") as f:
        companies = list(csv.DictReader(f))

    print(f"Loaded {len(companies)} companies from {infile_csv}")

    new_rows = []
    fetched_at = datetime.now(timezone.utc).isoformat()

    for i, company in enumerate(companies, 1):
        name = company.get("name", "").strip()
        alias = company.get("alias", "").strip()
        industry = company.get("industry", "").strip()
        rss_link = company.get("rss_link", "").strip()

        if not rss_link:
            print(f"[{i}/{len(companies)}] {name}: no rss_link, skipping")
            continue

        print(f"[{i}/{len(companies)}] Fetching {name}...")

        try:
            feed = fetch_feed(rss_link)
        except Exception as e:
            print(f"  ERROR fetching {name}: {e}")
            time.sleep(DELAY_BETWEEN_REQUESTS)
            continue

        if feed.bozo:
            print(f"  WARNING: feed parsed with issues ({feed.bozo_exception})")

        entry_count = 0
        for entry in feed.entries:
            link = entry.get("link", "").strip()
            title = entry.get("title", "").strip()
            if not link or not title:
                continue

            event_id = make_event_id(name, link)
            if event_id in seen_ids:
                continue  # already collected in a prior run

            new_rows.append({
                "event_id": event_id,
                "company_name": name,
                "alias": alias,
                "industry": industry,
                "title": title,
                "link": link,
                "published": normalize_published(entry),
                "summary": entry.get("summary", "").strip(),
                "fetched_at": fetched_at,
            })
            seen_ids.add(event_id)
            entry_count += 1

        print(f"  {entry_count} new entries")
        time.sleep(DELAY_BETWEEN_REQUESTS)

    # Append new rows as JSON Lines — one JSON object per line, no header,
    with open(outfile_jsonl, "a", encoding="utf-8") as f:
        for row in new_rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    print(f"\nDone. Added {len(new_rows)} new rows to {outfile_jsonl}")


if __name__ == "__main__":
    main()