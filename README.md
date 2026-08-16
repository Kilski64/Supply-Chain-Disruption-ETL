# Supply Chain Disruption ETL

Pulls news from each company's RSS feed, scores articles for relevance to supply chain
disruptions, and matches disruptions to company facilities using EPA facility data.
Output is loaded into a SQLite database.

## Pipeline

```
rss_links_script.py        adds rss_link 
match_frs_facilities.py    matches companies to EPA-registered facility locations

Extract.py                 pulls articles from each company's RSS feed
Transform.py                score relevance using sentence-transformers
locate_facilities.py       extract locations, match to known facilities
Load.py                     write results to SQLite
```

`rss_links_script.py` and `match_frs_facilities.py` are setup steps, run once per company
list rather than on every pipeline run.

## Setup

```
pip install feedparser sentence-transformers spacy
python -m pip install https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl
```

The second command installs the spaCy model directly. `python -m spacy download
en_core_web_sm` can fail with `OSError: [E050]` on some Windows setups; installing it as
a pip package avoids that.

## Directory Structure

Scripts assume they are run from the project root, with data under `csv\`:

```
project-root\
  rss_links_script.py
  match_frs_facilities.py
  Extract.py
  Transform.py
  locate_facilities.py
  Load.py
  csv\
    suppliers.csv                   original company list: name, alias, industry
    suppliers_with_rss.csv          + rss_link
    suppliers_with_facilities.csv   + matched EPA facility rows
    feed_events.jsonl               raw RSS articles
    feed_events_transformed.jsonl   + relevance scores
    feed_events_located.jsonl       + locations, matched facilities
    supply_chain.db                 final database
  frs_national_single\              extracted EPA facility data (large, gitignore)
  national_single.zip               cached EPA download (large, gitignore)
  sec_company_tickers.json          cached SEC ticker lookup (only used by rss_links_script.py)
```

## Stage Details

**rss_links_script.py** — Reads `suppliers.csv` and generates a Google News RSS URL per
company. Output: `suppliers_with_rss.csv`.

**match_frs_facilities.py** — Downloads EPA's national facility dataset and fuzzy-matches
company names against registered facilities. A company can match more than one facility,
producing multiple rows. Output: `suppliers_with_facilities.csv`.

**Extract.py** — Fetches each company's RSS feed, dedupes against previously collected
articles, appends new entries to `feed_events.jsonl`.

**Transform.py** — Reads `feed_events.jsonl` and scores each article's relevance using
`sentence-transformers` (`all-MiniLM-L6-v2`). Each disruption category is represented by
a small set of example sentences rather than a fixed keyword list; articles are scored by
cosine similarity to those examples. Adds `category_scores`, `disruption_categories`,
`relevance_score`, `is_relevant`. Output: `feed_events_transformed.jsonl`.

**locate_facilities.py** — Runs spaCy NER on relevant articles to extract place names,
then matches them against the company's own facility list. Matching is exact after
normalization rather than fuzzy, since fuzzy matching on short city names tends to
introduce more false positives than it resolves. Output: `feed_events_located.jsonl`.

**Load.py** — Writes records into `supply_chain.db`, normalized into three tables:
`events`, `event_categories`, `event_facilities`. Uses `INSERT OR REPLACE` keyed on
`event_id`, so re-running the load after a re-scored transform pass updates existing rows
instead of duplicating them.

## Usage

Run once, or whenever the company list changes:
```
python rss_links_script.py
python match_frs_facilities.py
```

Run the pipeline, in order:
```
python Extract.py
python Transform.py
python locate_facilities.py
python Load.py
```

## Database Schema

```sql
events (
  event_id, company_name, alias, industry, title, link,
  published, summary, source, fetched_at,
  relevance_score, is_relevant, loaded_at
)

event_categories (
  event_id, category, score, is_hit
)

event_facilities (
  event_id, registry_id, facility_name, city, state, lat, lon
)
```

## Known Limitations

- EPA FRS matching is name-based and not a verified link between company and facility;
  matches should be spot-checked, particularly for common company names. Private and
  non-US companies are often absent from the dataset entirely.
- The relevance threshold in `Transform.py` is a starting value and has not been tuned
  against real output.
- Location matching only checks city and state fields; articles referencing a region or
  landmark rather than a city name will not match even when a facility is clearly
  relevant.

## Possible Next Steps

- Scheduling (cron or Task Scheduler) to run the pipeline automatically
- A second article source (e.g. GDELT) to catch disruptions a company's own RSS feed
  might miss
- An LLM verification stage for high-scoring articles, to extract structured severity and
  duration detail beyond what NER and facility matching provide
- Deduplication of `suppliers_with_facilities.csv` at the source, if
  `match_frs_facilities.py` is producing repeated rows for the same company/facility pair
- Standardizing file capitalization (`Extract.py`/`Transform.py`/`Load.py` vs. the
  lowercase scripts) — harmless on Windows, but will break on a case-sensitive filesystem
  if this ever runs on Linux/Mac or gets pushed through certain CI setups
