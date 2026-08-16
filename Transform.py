import json
import os

import numpy as np
from sentence_transformers import SentenceTransformer

#  Config 

infile_jsonl = r"csv\feed_events.jsonl" 
outfile_jsonl = r"csv\feed_events_transformed.jsonl"

MODEL_NAME = "all-MiniLM-L6-v2"   
SIMILARITY_THRESHOLD = 0.35        
                                    
CATEGORY_EXAMPLES = {
    "labor": [
        "Workers went on strike demanding better pay and conditions",
        "Union members staged a walkout at the factory",
        "Labor shortage forces the company to cut production",
        "Employees organized a picket line outside the plant",
    ],
    "natural_weather": [
        "A hurricane damaged the manufacturing facility",
        "Flooding forced the plant to shut down operations",
        "An earthquake disrupted operations at the factory",
        "Wildfires threatened the company's distribution center",
    ],
    "logistics_shipping": [
        "Ships are stuck waiting outside a congested port",
        "Shipping containers have been delayed for weeks",
        "A blocked canal disrupted global shipping routes",
        "Freight delays are causing inventory shortages",
    ],
    "geopolitical": [
        "New tariffs were imposed on imported goods",
        "Export restrictions are limiting the company's supply chain",
        "Trade sanctions are affecting the company's overseas operations",
        "A trade war is disrupting cross-border shipments",
    ],
    "operational": [
        "The company halted production at its main plant",
        "A fire broke out at the manufacturing facility",
        "The factory temporarily closed due to equipment failure",
        "The company issued a recall over a safety defect",
    ],
    "supply_shortage": [
        "A global chip shortage is delaying production",
        "Raw material shortages are driving up costs",
        "A key supplier filed for bankruptcy",
        "Component shortages are causing assembly line slowdowns",
    ],
}


# Helpers 

def cosine_similarity_matrix(a, b):
    a_norm = a / np.linalg.norm(a, axis=1, keepdims=True)
    b_norm = b / np.linalg.norm(b, axis=1, keepdims=True)
    return a_norm @ b_norm.T


def build_category_embeddings(model, category_examples):
    category_names = list(category_examples.keys())
    all_examples = []
    example_category_idx = []  

    for cat_idx, cat in enumerate(category_names):
        for ex in category_examples[cat]:
            all_examples.append(ex)
            example_category_idx.append(cat_idx)

    embeddings = model.encode(all_examples, convert_to_numpy=True, normalize_embeddings=True)
    return category_names, embeddings, np.array(example_category_idx)


def score_articles(model, texts, category_names, category_embeddings, example_category_idx, threshold):
    article_embeddings = model.encode(texts, convert_to_numpy=True, normalize_embeddings=True, show_progress_bar=False)
    sims = cosine_similarity_matrix(article_embeddings, category_embeddings)  # (n_articles, n_examples)

    results = []
    for row in sims:
        cat_scores = {}
        for cat_idx, cat in enumerate(category_names):
            mask = example_category_idx == cat_idx
            best = float(row[mask].max())
            cat_scores[cat] = {"score": round(best, 4), "hit": best >= threshold}
        results.append(cat_scores)
    return results


# Main 

def main():
    if not os.path.exists(infile_jsonl):
        print(f"Input file not found: {infile_jsonl}")
        return

    print(f"Loading model '{MODEL_NAME}'...")
    model = SentenceTransformer(MODEL_NAME)

    print("Embedding category examples...")
    category_names, category_embeddings, example_category_idx = build_category_embeddings(model, CATEGORY_EXAMPLES)

    # Load all extracted events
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
    if not events:
        return

    texts = [f"{e.get('title', '')}. {e.get('summary', '')}".strip() for e in events]

    print("Scoring articles against categories...")
    scores = score_articles(
        model, texts, category_names, category_embeddings, example_category_idx, SIMILARITY_THRESHOLD
    )

    enriched = []
    for event, cat_scores in zip(events, scores):
        hit_categories = [cat for cat, s in cat_scores.items() if s["hit"]]
        relevance_score = round(max(s["score"] for s in cat_scores.values()), 4)

        out = dict(event)
        out["category_scores"] = {cat: s["score"] for cat, s in cat_scores.items()}
        out["disruption_categories"] = hit_categories
        out["relevance_score"] = relevance_score
        out["is_relevant"] = len(hit_categories) > 0
        enriched.append(out)

    with open(outfile_jsonl, "w", encoding="utf-8") as f:
        for row in enriched:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    relevant_count = sum(1 for e in enriched if e["is_relevant"])
    print(f"\nDone. Wrote {len(enriched)} rows to {outfile_jsonl}")
    print(f"{relevant_count} of {len(enriched)} flagged as relevant (threshold={SIMILARITY_THRESHOLD})")
    print("Tune SIMILARITY_THRESHOLD after reviewing real output — cosine similarity")
    print("distributions vary by model/domain, treat 0.35 as a starting guess.")


if __name__ == "__main__":
    main()