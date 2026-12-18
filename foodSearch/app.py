"""Semantic food search API, response-compatible with USDA FDC `GET /fdc/v1/foods/search`.

Run: uvicorn app:app --host 0.0.0.0 --port 8080   (after `python build_index.py`)
"""
import json
import math
import os
import re
import sqlite3
from functools import lru_cache
from pathlib import Path
from typing import List, Optional

import numpy as np
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastembed import TextEmbedding

DATA_DIR = Path(os.environ.get("DATA_DIR", Path(__file__).parent / "data"))
CANDIDATES = 20
LEXICAL_WEIGHT = 0.2
TYPE_BONUS = {"Foundation": 0.1, "SR Legacy": 0.06, "Survey (FNDDS)": 0.0}
RAW_BONUS = 0.05
EXTRA_TOKEN_PENALTY = 0.01

embeddings = np.load(DATA_DIR / "embeddings.npy")
model = TextEmbedding(
    (DATA_DIR / "model.txt").read_text().strip(),
    threads=max(1, min(4, os.cpu_count() or 1)),
)

docs = []
with sqlite3.connect(DATA_DIR / "foods.sqlite") as db:
    docs = [json.loads(doc) for (doc,) in db.execute("SELECT doc FROM foods ORDER BY row")]

data_types = np.array([doc["dataType"] for doc in docs])
data_type_masks = {
    data_type: data_types == data_type
    for data_type in set(data_types.tolist())
}

app = FastAPI(title="Nomnomicon food search")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET"], allow_headers=["*"])


@lru_cache(maxsize=1024)
def embed_query(query: str) -> np.ndarray:
    qvec = np.array(next(iter(model.query_embed(query))), dtype=np.float32)
    norm = np.linalg.norm(qvec)
    return qvec / norm if norm else qvec


def tokens(text: str) -> set:
    return {w[:-1] if len(w) > 3 and w.endswith("s") else w for w in re.findall(r"[a-z0-9]+", text.lower())}


@app.get("/health")
@app.get("/api/health")
@app.get("/food-search/health")
def health():
    return {"status": "ok", "foods": len(docs)}


@app.get("/fdc/v1/foods/search")
@app.get("/api/fdc/v1/foods/search")
@app.get("/food-search/fdc/v1/foods/search")
@app.get("/search")
@app.get("/api/search")
@app.get("/food-search/search")
def search(
    query: str = "",
    dataType: Optional[List[str]] = Query(None),
    pageSize: int = Query(50, ge=1, le=200),
    pageNumber: int = Query(1, ge=1),
    api_key: Optional[str] = None,
):
    query = query.strip()
    criteria = {"query": query, "generalSearchInput": query, "pageNumber": pageNumber,
                "numberOfResultsPerPage": pageSize, "pageSize": pageSize, "requireAllWords": False}
    if not query:
        return {"totalHits": 0, "currentPage": pageNumber, "totalPages": 0,
                "pageList": [], "foodSearchCriteria": criteria, "foods": []}

    qvec = embed_query(query.lower())
    sims = embeddings @ qvec
    if dataType:
        allowed = np.zeros(len(docs), dtype=bool)
        for selected_type in dataType:
            allowed |= data_type_masks.get(selected_type, np.zeros(len(docs), dtype=bool))
        sims = np.where(allowed, sims, -np.inf)

    top = np.argpartition(-sims, min(CANDIDATES - 1, len(sims) - 1))[:CANDIDATES]
    top = top[np.isfinite(sims[top])]
    top = sorted(top, key=lambda i: float(sims[i]), reverse=True)

    qtokens = tokens(query)
    scored = []
    for i in top:
        doc = dict(docs[int(i)])
        dtokens = tokens(doc["description"])
        overlap = len(qtokens & dtokens) / len(qtokens) if qtokens else 0.0
        extra = min(len(dtokens - qtokens), 8)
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
