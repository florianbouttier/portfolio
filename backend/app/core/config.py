from pathlib import Path

from pydantic import BaseModel


class Settings(BaseModel):
    root_dir: Path = Path(__file__).resolve().parents[3]
    data_dir: Path = root_dir / "data"
    parquet_dir: Path = data_dir / "parquet"
    ibkr_dir: Path = data_dir / "ibkr"
    prices_path: Path = data_dir / "prices" / "prices.csv"
    transactions_parquet: Path = parquet_dir / "transactions.parquet"
    positions_parquet: Path = parquet_dir / "positions_latest.parquet"


settings = Settings()
settings.parquet_dir.mkdir(parents=True, exist_ok=True)
settings.ibkr_dir.mkdir(parents=True, exist_ok=True)
