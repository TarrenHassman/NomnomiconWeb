"""Build the semantic search index from the FoodData Central CSV dump.

Usage: python build_index.py [--csv-dir DIR] [--out-dir data]

Writes data/foods.sqlite (one USDA-shaped JSON document per food) and
data/embeddings.npy (L2-normalised vectors, row-aligned with the sqlite `row` column).
"""
import argparse
import csv
import json
import sqlite3
import sys
from pathlib import Path

import numpy as np
from fastembed import TextEmbedding

MODEL_NAME = "BAAI/bge-large-en-v1.5"

# food.csv data_type -> label used by the USDA search API (and the Flutter DataTypeEnum).
DATA_TYPES = {
    "foundation_food": "Foundation",
    "sr_legacy_food": "SR Legacy",
    "survey_fndds_food": "Survey (FNDDS)",
}
# Units the Flutter UnitName enum can parse.
ALLOWED_UNITS = {"G", "IU", "KCAL", "kJ", "MG", "UG"}

csv.field_size_limit(sys.maxsize)


def read(path: Path):
    with open(path, newline="", encoding="utf-8") as f:
        yield from csv.DictReader(f)


def num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def main():
    here = Path(__file__).parent
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv-dir", type=Path, default=here / "FoodData_Central_csv_2026-10-29")
    ap.add_argument("--out-dir", type=Path, default=here / "data")
    args = ap.parse_args()
    d, out = args.csv_dir, args.out_dir
    out.mkdir(parents=True, exist_ok=True)

    foods = {}
    for r in read(d / "food.csv"):
        label = DATA_TYPES.get(r["data_type"])
        if label:
            foods[r["fdc_id"]] = {
                "fdcId": int(r["fdc_id"]),
                "description": r["description"],
                "dataType": label,
                "foodCategoryId": r["food_category_id"],
                "publishedDate": r["publication_date"],
            }
    print(f"{len(foods)} generic foods")

    categories = {r["id"]: r["description"] for r in read(d / "food_category.csv")}
    wweia = {r["wweia_food_category"]: r["wweia_food_category_description"]
             for r in read(d / "wweia_food_category.csv")}
    for r in read(d / "survey_fndds_food.csv"):
        f = foods.get(r["fdc_id"])
        if f:
            f["foodCode"] = int(r["food_code"])
            f["foodCategory"] = wweia.get(r["wweia_category_code"])
    for fname in ("foundation_food.csv", "sr_legacy_food.csv"):
        for r in read(d / fname):
            f = foods.get(r["fdc_id"])
            if f and r.get("NDB_number", "").isdigit():
                f["ndbNumber"] = int(r["NDB_number"])
    for f in foods.values():
        # Foundation/SR rows carry a numeric category id; Survey rows get the WWEIA name above.
        cid = f.pop("foodCategoryId")
        f.setdefault("foodCategory", categories.get(cid) or (cid if cid and not cid.isdigit() else None))

    nutrients = {r["id"]: r for r in read(d / "nutrient.csv") if r["unit_name"] in ALLOWED_UNITS}
    for f in foods.values():
        f["foodNutrients"] = []
    seen = set()
    for r in read(d / "food_nutrient.csv"):
        f = foods.get(r["fdc_id"])
        n = nutrients.get(r["nutrient_id"])
        amount = num(r["amount"])
        if f is None or n is None or amount is None or (r["fdc_id"], r["nutrient_id"]) in seen:
            continue
        seen.add((r["fdc_id"], r["nutrient_id"]))
        f["foodNutrients"].append({
            "nutrientId": int(n["id"]),
            "nutrientName": n["name"],
            "nutrientNumber": n["nutrient_nbr"],
            "unitName": n["unit_name"],
            "value": amount,
            "rank": int(float(n["rank"])) if num(n["rank"]) is not None else None,
        })
    for f in foods.values():
        f["foodNutrients"].sort(key=lambda x: x["rank"] if x["rank"] is not None else 1e9)

    units = {r["id"]: r["name"] for r in read(d / "measure_unit.csv")}
    for f in foods.values():
        f["foodMeasures"] = []
    for r in read(d / "food_portion.csv"):
        f = foods.get(r["fdc_id"])
        grams = num(r["gram_weight"])
        if f is None or grams is None:
            continue
        amount = num(r["amount"]) or 1.0
        unit = units.get(r["measure_unit_id"], "")
        unit = "" if unit == "undetermined" else unit
        modifier = r["modifier"] or ""
        # FNDDS modifiers are numeric portion codes, not display text.
        label = modifier if modifier and not modifier.isdigit() else ""
        if r["portion_description"]:
            text = " ".join(p for p in (r["portion_description"], label) if p)
        else:
            text = " ".join(p for p in (f"{amount:g}", unit, label) if p)
        f["foodMeasures"].append({
            "disseminationText": text,
            "gramWeight": grams,
            "id": int(r["id"]),
            "modifier": modifier,
            "rank": int(r["seq_num"]) if r["seq_num"].isdigit() else None,
            "measureUnitAbbreviation": "undetermined",
            "measureUnitName": "undetermined",
            "measureUnitId": int(r["measure_unit_id"]) if r["measure_unit_id"].isdigit() else None,
        })

    docs = sorted(foods.values(), key=lambda f: f["fdcId"])
    texts = [
        ". ".join(p for p in (f["description"], f.get("foodCategory")) if p)
        for f in docs
    ]
    print(f"embedding {len(texts)} foods with {MODEL_NAME}")
    model = TextEmbedding(MODEL_NAME)
    vectors = np.array(list(model.embed(texts, batch_size=128)), dtype=np.float32)
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    np.save(out / "embeddings.npy", vectors)

    db_path = out / "foods.sqlite"
    db_path.unlink(missing_ok=True)
    db = sqlite3.connect(db_path)
    db.execute("CREATE TABLE foods (row INTEGER PRIMARY KEY, fdc_id INTEGER, doc TEXT)")
    db.executemany(
        "INSERT INTO foods VALUES (?, ?, ?)",
        [(i, f["fdcId"], json.dumps(f, separators=(",", ":"))) for i, f in enumerate(docs)],
    )
    db.commit()
    db.close()
    (out / "model.txt").write_text(MODEL_NAME)
    print(f"wrote {len(docs)} foods to {out}")


if __name__ == "__main__":
    main()
