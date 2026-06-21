# Fraud Sentinel AI

Fraud Sentinel AI is a local fraud analysis prototype with:

- A FastAPI backend for single-transaction and batch fraud scoring.
- A Vercel-friendly heuristic risk scorer for production deployment.
- A Next.js frontend for transaction review, batch dashboards, and drill-down samples.
- Optional OpenRouter-powered analyst summaries when `OPENROUTER_API_KEY` is configured.

## Project Layout

```text
backend/      FastAPI app, schemas, ML artifact/training code, ML/LLM/batch services
frontend/     Next.js app and UI components
*.csv         Local PaySim datasets, ignored by Git
venv/         Local Python environment, ignored by Git
```

## Backend

```bash
cd backend
python -m venv ../venv
../venv/Scripts/pip install -r requirements.txt
../venv/Scripts/uvicorn main:app --reload
```

Create `backend/.env` from `backend/.env.example` to enable LLM reports.

## Frontend

```bash
cd frontend
npm install
npm run dev
```

Set `NEXT_PUBLIC_API_BASE_URL` in `frontend/.env.local` if the backend is not running on `http://localhost:8000`.

## Deployment

Deploy the frontend and backend as separate Vercel projects.

### Frontend on Vercel

Use the repository root as the Vercel project root. The root `vercel.json` deploys only the frontend service from `frontend/`.

Set this environment variable after the backend project is deployed:

```text
NEXT_PUBLIC_API_BASE_URL=https://your-backend-vercel-url
```

### Backend on Vercel

Create a separate Vercel project for the backend and set the Vercel project root directory to `backend`.

The backend project uses `backend/vercel.json`, which deploys `main.py` with `@vercel/python` and excludes non-runtime files from the function bundle. The root `vercel.json` intentionally does not include the backend service because deploying both services from the root caused the backend bundle to exceed Vercel's function size limit.

## Model Training

Place `paysim.csv` in the project root, then run:

```bash
../venv/Scripts/python ml/train_model.py
```

The training script writes `backend/ml/fraud_model.joblib`. The Vercel backend excludes `backend/ml/` from its serverless bundle and uses the lightweight scorer in `backend/services/ml_service.py` to stay under Vercel's function size limit.
