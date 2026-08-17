from pathlib import Path

from pydantic import BaseModel


class Settings(BaseModel):
    root_dir: Path = Path(__file__).resolve().parents[3]
    data_dir: Path = root_dir / "data"
    parquet_dir: Path = data_dir / "parquet"
    ibkr_dir: Path = data_dir / "ibkr"
    prices_path: Path = data_dir / "prices" / "prices.csv"
    price_vintages_dir: Path = data_dir / "cache" / "price_vintages"
    transactions_parquet: Path = parquet_dir / "transactions.parquet"
    sample_transactions_parquet: Path = parquet_dir / "transactions_sample.parquet"
    ibkr_transactions_parquet: Path = parquet_dir / "transactions_ibkr.parquet"
    positions_parquet: Path = parquet_dir / "positions_history.parquet"
    positions_current_parquet: Path = parquet_dir / "positions_current.parquet"
    positions_daily_diffs_parquet: Path = parquet_dir / "positions_daily_diffs.parquet"
    methodology_identity_path: Path = root_dir / "methodology_identity.json"


settings = Settings()
settings.parquet_dir.mkdir(parents=True, exist_ok=True)
settings.ibkr_dir.mkdir(parents=True, exist_ok=True)
