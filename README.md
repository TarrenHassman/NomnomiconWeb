# Nomnomicon Web

The Vite site is hosted on Firebase Hosting. Requests under `/api/` are routed
to the `nomnomicon-api` Cloud Run service in `us-central1`, which runs the
FastAPI recommendation server from the sibling `machineLearning` repository.
See [the API documentation](../../machineLearning/API.md) for request and
response details. The index is built from every row of
`~/Downloads/archive/recipes_dataset.csv` by default. Rebuild it before deploying
the API after changing the source CSV.

## Local development

In the `machineLearning` directory, create a Python environment, install
`recipe-requirements.txt`, and run:

```bash
uvicorn server:app --host 127.0.0.1 --port 8000
```

The first startup downloads the `all-MiniLM-L6-v2` model. In this directory,
run `npm install` and `npm run dev`. Vite proxies `/api/` to the local API;
check it at `http://localhost:5173/api/health`. To test the API routes, install
`httpx` in the Python environment and run `python -m unittest -v test_server`
from `machineLearning`.

## Deployment

Cloud Run requires a Firebase Blaze project with billing enabled, the Cloud Run,
Cloud Build and Artifact Registry APIs enabled, the Google Cloud CLI, and
permissions to deploy and allow public invocations. Deploy the API first from
`machineLearning`:

```bash
gcloud run deploy nomnomicon-api --source . --project nomnomicon-6fb2f --region us-central1 --allow-unauthenticated --memory 2Gi --cpu 2 --max-instances 2
```

The image includes the sample index and downloads the default embedding model
at build time. Rebuild the image when changing the index or model, and ensure
the index was generated using the same model. Then build and deploy Hosting
from this directory:

```bash
npm ci
npm run build
npx firebase deploy --only hosting --project nomnomicon-6fb2f
```

Verify `https://nomnomicon-6fb2f.web.app/api/health` and send API requests to
the same origin. The Cloud Run service is publicly invokable, including through
its own URL. Cloud Run and build usage can incur charges. The Hosting rewrite
and deployment command must use the same service name and region.
