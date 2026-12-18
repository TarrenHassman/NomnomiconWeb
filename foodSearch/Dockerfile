FROM python:3.12-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py build_index.py ./
COPY data ./data
# Cache the embedding model in the image so cold starts need no download.
ENV FASTEMBED_CACHE_PATH=/srv/model_cache
RUN python -c "from fastembed import TextEmbedding; TextEmbedding(open('data/model.txt').read().strip())"
ENV PORT=8080
CMD uvicorn app:app --host 0.0.0.0 --port $PORT
