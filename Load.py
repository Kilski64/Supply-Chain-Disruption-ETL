import json
import os
import sqlite3

# Config 

infile_jsonl = r"csv\feed_events_located.jsonl"   # output of locate_facilities.py
db_path = r"csv\supply_chain.db"

# Schema 

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    event_id            TEXT PRIMARY KEY,
    company_name        TEXT,
    alias               TEXT,
    industry            TEXT,
    title               TEXT,
    link                TEXT,
    published           TEXT,
    summary             TEXT,
    source              TEXT,
    fetched_at          TEXT,
    relevance_score     REAL,
    is_relevant         INTEGER,
    loaded_at           TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS event_categories (
    event_id    TEXT,
    category    TEXT,
    score       REAL,
    is_hit      INTEGER,
    PRIMARY KEY (event_id, category),
    FOREIGN KEY (event_id) REFERENCES events(event_id)
);

CREATE TABLE IF NOT EXISTS event_facilities (
    event_id        TEXT,
    registry_id     TEXT,
    facility_name   TEXT,
    city            TEXT,
    state           TEXT,
    lat             TEXT,
    lon             TEXT,
    PRIMARY KEY (event_id, registry_id),
    FOREIGN KEY (event_id) REFERENCES events(event_id)
);

CREATE INDEX IF NOT EXISTS idx_events_company ON events(company_name);
CREATE INDEX IF NOT EXISTS idx_events_relevant ON events(is_relevant);
CREATE INDEX IF NOT EXISTS idx_events_published ON events(published);
CREATE INDEX IF NOT EXISTS idx_categories_category ON event_categories(category);
CREATE INDEX IF NOT EXISTS idx_facilities_registry ON event_facilities(registry_id);
"""


#  Helpers 

def load_jsonl(path):
    records = []
    if not os.path.exists(path):
        print(f"Input file not found: {path}")
        return records
    with open(path, "r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                print(f"WARNING: skipped malformed line {line_no}")
    return records


def upsert_event(conn, record):
    conn.execute(
        """
        INSERT OR REPLACE INTO events (
            event_id, company_name, alias, industry, title, link,
            published, summary, source, fetched_at, relevance_score, is_relevant
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            record.get("event_id", ""),
            record.get("company_name", ""),
            record.get("alias", ""),
            record.get("industry", ""),
            record.get("title", ""),
            record.get("link", ""),
            record.get("published", ""),
            record.get("summary", ""),
            record.get("source", ""),
            record.get("fetched_at", ""),
            record.get("relevance_score", 0.0),
            1 if record.get("is_relevant") else 0,
        ),
    )

    event_id = record.get("event_id", "")

    conn.execute("DELETE FROM event_categories WHERE event_id = ?", (event_id,))
    category_scores = record.get("category_scores", {})
    hit_categories = set(record.get("disruption_categories", []))
    for category, score in category_scores.items():
        conn.execute(
            "INSERT OR REPLACE INTO event_categories (event_id, category, score, is_hit) VALUES (?, ?, ?, ?)",
            (event_id, category, score, 1 if category in hit_categories else 0),
        )

    conn.execute("DELETE FROM event_facilities WHERE event_id = ?", (event_id,))
    seen_registry_ids = set()
    for fac in record.get("matched_facilities", []):
        registry_id = fac.get("registry_id", "")
        if registry_id in seen_registry_ids:
            continue
        seen_registry_ids.add(registry_id)
        conn.execute(
            """
            INSERT OR REPLACE INTO event_facilities (event_id, registry_id, facility_name, city, state, lat, lon)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event_id,
                registry_id,
                fac.get("facility_name", ""),
                fac.get("city", ""),
                fac.get("state", ""),
                fac.get("lat", ""),
                fac.get("lon", ""),
            ),
        )


# Main 

def main():
    records = load_jsonl(infile_jsonl)
    print(f"Loaded {len(records)} records from {infile_jsonl}")
    if not records:
        return

    conn = sqlite3.connect(db_path)
    conn.executescript(SCHEMA)

    for record in records:
        if not record.get("event_id"):
            continue
        upsert_event(conn, record)

    conn.commit()

    total = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    relevant = conn.execute("SELECT COUNT(*) FROM events WHERE is_relevant = 1").fetchone()[0]
    with_facility = conn.execute(
        "SELECT COUNT(DISTINCT event_id) FROM event_facilities"
    ).fetchone()[0]

    conn.close()

    print(f"\nDone. Loaded into {db_path}")
    print(f"  {total} total events")
    print(f"  {relevant} flagged relevant")
    print(f"  {with_facility} matched to at least one facility")
    print("\nExample query to try:")
    print("  sqlite3 " + db_path)
    print("  SELECT company_name, title, published FROM events WHERE is_relevant = 1 ORDER BY published DESC LIMIT 10;")


if __name__ == "__main__":
    main()