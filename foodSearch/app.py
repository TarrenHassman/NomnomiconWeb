"""Semantic food search API, response-compatible with USDA FDC `GET /fdc/v1/foods/search`.

Run: uvicorn app:app --host 0.0.0.0 --port 8080   (after `python build_index.py`)
"""
import json
import math
import os
import re
import sqlite3
from pathlib import Path
from typing import List, Optional

import numpy as np
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastembed import TextEmbedding

DATA_DIR = Path(os.environ.get("DATA_DIR", Path(__file__).parent / "data"))
CANDIDATES = 200  # semantic candidates re-ranked per request
LEXICAL_WEIGHT = 0.2
TYPE_BONUS = {"Foundation": 0.1, "SR Legacy": 0.06, "Survey (FNDDS)": 0.0}
RAW_BONUS = 0.05
EXTRA_TOKEN_PENALTY = 0.01

embeddings = np.load(DATA_DIR / "embeddings.npy")
model = TextEmbedding((DATA_DIR / "model.txt").read_text().strip())
db = sqlite3.connect(DATA_DIR / "foods.sqlite", check_same_thread=False)
# Row-aligned data type per embedding, used for the `dataType` filter.
data_types = np.array(
    [json.loads(d)["dataType"] for (d,) in db.execute("SELECT doc FROM foods ORDER BY row")]
)

app = FastAPI(title="Nomnomicon food search")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET"], allow_headers=["*"])


def tokens(text: str) -> set:
    return {w[:-1] if len(w) > 3 and w.endswith("s") else w for w in re.findall(r"[a-z0-9]+", text.lower())}


@app.get("/health")
def health():
    return {"status": "ok", "foods": len(data_types)}


@app.get("/fdc/v1/foods/search")
@app.get("/search")
def search(
    query: str = "",
    dataType: Optional[List[str]] = Query(None),
    pageSize: int = Query(50, ge=1, le=200),
    pageNumber: int = Query(1, ge=1),
    api_key: Optional[str] = None,  # accepted and ignored, for drop-in compatibility
):
    query = query.strip()
    criteria = {"query": query, "generalSearchInput": query, "pageNumber": pageNumber,
                "numberOfResultsPerPage": pageSize, "pageSize": pageSize, "requireAllWords": False}
    if not query:
        return {"totalHits": 0, "currentPage": pageNumber, "totalPages": 0,
                "pageList": [], "foodSearchCriteria": criteria, "foods": []}

    qvec = np.array(next(iter(model.query_embed(query))), dtype=np.float32)
    qvec /= np.linalg.norm(qvec)
    sims = embeddings @ qvec
    if dataType:
        sims = np.where(np.isin(data_types, dataType), sims, -np.inf)
    top = np.argsort(-sims)[:CANDIDATES]
    top = top[np.isfinite(sims[top])]

    marks = ",".join("?" * len(top))
    rows = dict(db.execute(f"SELECT row, doc FROM foods WHERE row IN ({marks})", [int(i) for i in top]))
    qtokens = tokens(query)
    scored = []
    for i in top:
        doc = json.loads(rows[int(i)])
        dtokens = tokens(doc["description"])
        overlap = len(qtokens & dtokens) / len(qtokens) if qtokens else 0.0
        extra = min(len(dtokens - qtokens), 8)
        # Prefer lab-analysed, raw, concise entries: these are the base ingredients users search for.
        doc["score"] = (float(sims[i]) + LEXICAL_WEIGHT * overlap + TYPE_BONUS[doc["dataType"]]
                        + (RAW_BONUS if "raw" in dtokens else 0.0) - EXTRA_TOKEN_PENALTY * extra)
        scored.append(doc)
    scored.sort(key=lambda d: -d["score"])

    total = len(scored)
    pages = math.ceil(total / pageSize)
    start = (pageNumber - 1) * pageSize
    return {"totalHits": total, "currentPage": pageNumber, "totalPages": pages,
            "pageList": list(range(1, pages + 1)), "foodSearchCriteria": criteria,
            "foods": scored[start:start + pageSize]}
