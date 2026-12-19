"""Konfigurasi path tunggal untuk DWBI_Lanjutan.

Aturan utama:
- SUMBER (folder kelompok, data/, docs/ asli) hanya dibaca. Tidak pernah ditulis.
- TUJUAN TULIS hanya di dalam DWBI_Lanjutan/ (OUT_DIR dan turunannya).
"""
from __future__ import annotations

import os
from pathlib import Path

# ---------------------------------------------------------------- lokasi
WORK_DIR = Path(__file__).resolve().parents[1]          # .../DWBI_Lanjutan
ROOT_DIR = WORK_DIR.parent                              # root Tugas Besar DWBI


def _find_group_dir() -> Path | None:
    """Cari folder yang diawali 'DWBI_Kelompok 1_PS1SI-08-REG1_Retail & E-Commerce'
    (termasuk jika terbungkus subfolder bernama mirip)."""
    override = os.environ.get("DWBI_KELOMPOK_DIR")
    if override:
        return Path(override)
    prefix = "DWBI_Kelompok 1_PS1SI-08-REG1_Retail & E-Commerce"
    for cand in sorted(ROOT_DIR.glob(prefix + "*")):
        if not cand.is_dir():
            continue
        if (cand / "export_ETL").is_dir():
            return cand
        for sub in sorted(cand.glob(prefix + "*")):
            if (sub / "export_ETL").is_dir():
                return sub
    return None


GROUP_DIR = _find_group_dir()                           # SUMBER (baca-saja)
EXPORT_DIR = GROUP_DIR / "export_ETL" if GROUP_DIR else None
SQLITE_PATH = GROUP_DIR / "dw_bike_retail.db" if GROUP_DIR else None
DDL_MYSQL = GROUP_DIR / "dw_bike_retail_ddl_mysql.sql" if GROUP_DIR else None
STAR_PNG = GROUP_DIR / "Star Scheme.png" if GROUP_DIR else None
JOBLIB_PATH = GROUP_DIR / "best_model_bike_retail.joblib" if GROUP_DIR else None
DATA1_CLEAN = GROUP_DIR / "data1_clean.csv" if GROUP_DIR else None
DATA2_CLEAN = GROUP_DIR / "data2_clean.csv" if GROUP_DIR else None
RAW_XLSX = GROUP_DIR / "Data 1_Main Dataset_Bike Sales In Europe.xlsx" if GROUP_DIR else None
RAW_JSON = GROUP_DIR / "Data 2_Supporting_Customer_Market_Benchmark.json" if GROUP_DIR else None
LOCAL_RAW_JSON = ROOT_DIR / "data" / "Data_2_Supporting_Customer_Market_Benchmark.json"  # referensi lokal
LOCAL_DOCS = ROOT_DIR / "docs"

# ---------------------------------------------------------------- tujuan tulis
MAIN_OUT_DIR = WORK_DIR / "output"
MANIFEST_DIR = MAIN_OUT_DIR / "validation"     # hash sumber 'sebelum' selalu dibaca dari sini
# Untuk uji pipeline berulang pada tujuan terisolasi: DWBI_OUT_DIR=<folder di dalam DWBI_Lanjutan>
OUT_DIR = Path(os.environ["DWBI_OUT_DIR"]).resolve() if os.environ.get("DWBI_OUT_DIR") else MAIN_OUT_DIR
if WORK_DIR.resolve() not in OUT_DIR.parents and OUT_DIR != WORK_DIR.resolve():
    raise PermissionError(f"DWBI_OUT_DIR harus berada di dalam DWBI_Lanjutan: {OUT_DIR}")
FIG_DIR = OUT_DIR / "figures"
KPI_DIR = OUT_DIR / "kpi"
PRED_DIR = OUT_DIR / "predictions"
VAL_DIR = OUT_DIR / "validation"
LOG_DIR = OUT_DIR / "validation"

WRITE_DIRS = [FIG_DIR, KPI_DIR, PRED_DIR, VAL_DIR]

# ---------------------------------------------------------------- skema tetap kelompok
TABLE_ORDER = [  # urutan muat: empat dimensi dulu, lalu dua fakta
    "dim_customer", "dim_geography", "dim_date", "dim_product",
    "fact_bike_sales", "fact_market_benchmark",
]
SCHEMA = {
    "dim_customer": ["customer_key", "customer_id", "gender", "marital_status", "education", "occupation",
                     "home_owner", "age", "age_group", "income", "children", "cars", "commute_distance"],
    "dim_date": ["date_key", "full_date", "year", "quarter", "month", "month_name", "day", "date_level"],
    "dim_geography": ["geography_key", "region", "country", "state"],
    "dim_product": ["product_key", "product_category", "sub_category", "product"],
    "fact_bike_sales": ["sales_key", "date_key", "geography_key", "product_key", "customer_gender",
                        "customer_age", "age_group", "order_quantity", "unit_cost", "unit_price",
                        "profit", "cost", "revenue"],
    "fact_market_benchmark": ["benchmark_key", "customer_key", "geography_key", "date_key", "purchased_bike",
                              "industry_market_value_usd", "industry_yoy_growth_pct", "data_source_type"],
}
PRIMARY_KEYS = {"dim_customer": "customer_key", "dim_date": "date_key", "dim_geography": "geography_key",
                "dim_product": "product_key", "fact_bike_sales": "sales_key",
                "fact_market_benchmark": "benchmark_key"}
FOREIGN_KEYS = [  # (tabel_fakta, kolom, tabel_dimensi, kolom_dimensi)
    ("fact_bike_sales", "date_key", "dim_date", "date_key"),
    ("fact_bike_sales", "geography_key", "dim_geography", "geography_key"),
    ("fact_bike_sales", "product_key", "dim_product", "product_key"),
    ("fact_market_benchmark", "customer_key", "dim_customer", "customer_key"),
    ("fact_market_benchmark", "geography_key", "dim_geography", "geography_key"),
    ("fact_market_benchmark", "date_key", "dim_date", "date_key"),
]
EXPECTED_ROWS = {"dim_customer": 1000, "dim_date": 1890, "dim_geography": 59, "dim_product": 138,
                 "fact_bike_sales": 112034, "fact_market_benchmark": 1000}
CONTROL = {"sales_rows": 112034, "revenue": 84823707, "profit": 32044524, "quantity": 1333675,
           "benchmark_rows": 1000, "buyers": 481, "country_year_pairs": 36}

# ---------------------------------------------------------------- parameter analisis
RANDOM_STATE = 42
TEST_SIZE = 0.20
TOP_FRACTION = 0.20            # 20% skor tertinggi
PARTIAL_YEAR_MAX_MONTH = 7     # 2014 dan 2016 berhenti pada Juli
# Target KPI = USULAN (bukan keputusan kelompok). Dasarnya ditulis di docs/KPI_DEFINITION.md.
TARGETS = {
    "K1": 0.50,    # proporsi pembeli >= 50% (acuan: titik impas, separuh responden)
    "K2": 10.0,    # kesenjangan antar kelompok umur <= 10 poin persentase (lebih kecil lebih baik)
    "K3": 0.55,    # segmen prioritas = tingkat umum target (50%) + 5 poin
    "K4": 1.25,    # lift 20% teratas >= 1,25 (acak = 1,0) <=> capture >= 25% (acak = 20%)
    "K5": 0.55,    # perkiraan tingkat pembelian 20% prospek teratas >= 55% (sama dengan K3)
    "C1": None,    # margin laba >= margin periode pembanding yang setara (dihitung dari data)
    "C2": 0.0,     # pertumbuhan YoY like-for-like >= 0% (tidak turun)
}
PRIORITY_INCOME_MIN = 60       # segmen prioritas = income >= 60 (satuan data kelompok; kemungkinan ribu USD)
MIN_N_RATE = 30                # sampel minimum untuk menilai suatu tingkat
MIN_N_SCORE = 50               # sampel uji minimum untuk KPI berbasis skor


def ensure_write_dirs() -> None:
    for d in WRITE_DIRS:
        d.mkdir(parents=True, exist_ok=True)


def assert_safe_write(path: Path | str) -> Path:
    """Tolak penulisan di luar DWBI_Lanjutan/ atau di dalam folder sumber."""
    p = Path(path).resolve()
    work = WORK_DIR.resolve()
    if work != p and work not in p.parents:
        raise PermissionError(f"Penulisan di luar DWBI_Lanjutan ditolak: {p}")
    if GROUP_DIR is not None and GROUP_DIR.resolve() in p.parents:
        raise PermissionError(f"Penulisan ke folder sumber kelompok ditolak: {p}")
    return p
