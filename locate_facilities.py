import csv
import json
import os
import re

import spacy

# Config 

infile_jsonl = r"csv\feed_events_transformed.jsonl"   
facilities_csv = r"csv\suppliers_with_facilities.csv"  
outfile_jsonl = r"csv\feed_events_located.jsonl"

ONLY_RELEVANT = True   

LOCATION_LABELS = {"GPE", "LOC", "FAC"}


# Helpers

def normalize_place(name):
    name = name.lower().strip()
    name = re.sub(r"^\s*(the|a|an)\s+", "", name)
    name = re.sub(r"[^a-z0-9 ]", "", name)
    return name.strip()


def load_facilities_by_company(path):
    by_company = {}
    if not os.path.exists(path):
        print(f"WARNING: facilities file not found: {path} — location matching will find nothing.")
        return by_company

    with open(path, "r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            company = row.get("name", "").strip()
            registry_id = row.get("frs_registry_id", "").strip()
            if not company or not registry_id:
                continue

            by_company.setdefault(company, []).append({
                "registry_id": registry_id,
                "facility_name": row.get("frs_facility_name", ""),
                "city": row.get("frs_city", ""),
                "state": row.get("frs_state", ""),
                "lat": row.get("frs_lat", ""),
                "lon": row.get("frs_lon", ""),
                "city_norm": normalize_place(row.get("frs_city", "")),
                "state_norm": normalize_place(row.get("frs_state", "")),
            })

    print(f"Loaded facilities for {len(by_company)} companies from {path}")
    return by_company


def extract_locations(nlp, text):
    if not text.strip():
        return []
    doc = nlp(text)
    places = []
    for ent in doc.ents:
        if ent.label_ in LOCATION_LABELS:
            places.append(ent.text)
    return places


def match_facilities(extracted_places, company_facilities):
    if not extracted_places or not company_facilities:
        return []

    normalized_mentions = {normalize_place(p) for p in extracted_places}
    matched = []
    for fac in company_facilities:
        if fac["city_norm"] and fac["city_norm"] in normalized_mentions:
            matched.append(fac)
        elif fac["state_norm"] and fac["state_norm"] in normalized_mentions:
            matched.append(fac)

    return matched


# Main 

def main():
    if not os.path.exists(infile_jsonl):
        print(f"Input file not found: {infile_jsonl}")
        return

    print("Loading spaCy model...")
    nlp = spacy.load("en_core_web_sm")

    facilities_by_company = load_facilities_by_company(facilities_csv)

    events = []
    with open(infile_jsonl, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue

    print(f"Loaded {len(events)} events from {infile_jsonl}")

    processed = 0
    matched_count = 0
    skipped_irrelevant = 0

    with open(outfile_jsonl, "w", encoding="utf-8") as out_f:
        for event in events:
            if ONLY_RELEVANT and not event.get("is_relevant", False):
                skipped_irrelevant += 1
                out_row = dict(event)
                out_row["extracted_locations"] = []
                out_row["matched_facilities"] = []
                out_f.write(json.dumps(out_row, ensure_ascii=False) + "\n")
                continue

            text = f"{event.get('title', '')}. {event.get('summary', '')}".strip()
            places = extract_locations(nlp, text)

            company_facilities = facilities_by_company.get(event.get("company_name", ""), [])
            matches = match_facilities(places, company_facilities)

            out_row = dict(event)
            out_row["extracted_locations"] = places
            out_row["matched_facilities"] = matches
            out_f.write(json.dumps(out_row, ensure_ascii=False) + "\n")

            processed += 1
            if matches:
                matched_count += 1

    print(f"\nDone. Wrote {len(events)} rows to {outfile_jsonl}")
    print(f"{processed} articles ran through NER ({skipped_irrelevant} skipped as not relevant)")
    print(f"{matched_count} articles matched to at least one known facility")


if __name__ == "__main__":
    main()
