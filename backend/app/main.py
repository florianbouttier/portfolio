from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router
from app.core.config import settings
from app.services.ingest import normalize_transactions
import polars as pl


app = FastAPI(title="Portfolio Analytics API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.on_event("startup")
def bootstrap_sample_data() -> None:
    if settings.sample_transactions_parquet.exists():
        return
    sample_path = settings.data_dir / "fixtures" / "sample_transactions.csv"
    if not sample_path.exists():
        return
    raw = pl.read_csv(sample_path, try_parse_dates=True)
    normalized = normalize_transactions(raw.with_columns(pl.lit("DEMO").alias("source")))
    settings.parquet_dir.mkdir(parents=True, exist_ok=True)
    normalized.write_parquet(settings.sample_transactions_parquet)
