"""Pemuat warehouse kelompok (BACA-SAJA).

Dua sumber setara: SQLite kelompok (mode=ro, immutable) atau enam CSV export_ETL.
Tidak ada operasi tulis ke sumber.
"""
from __future__ import annotations

import sqlite3
from urllib.parse import quote

import pandas as pd

import config as C


def connect_readonly() -> sqlite3.Connection:
    """Buka SQLite kelompok hanya-baca. immutable=1 mencegah file -wal/-journal dibuat."""
    if C.SQLITE_PATH is None or not C.SQLITE_PATH.exists():
        raise FileNotFoundError("dw_bike_retail.db tidak ditemukan")
    uri = "file:" + quote(C.SQLITE_PATH.as_posix(), safe="/:") + "?mode=ro&immutable=1"
    con = sqlite3.connect(uri, uri=True)
    con.execute("PRAGMA query_only = ON")
    return con


def load_from_sqlite() -> dict[str, pd.DataFrame]:
    con = connect_readonly()
    try:
        return {t: pd.read_sql_query(f'SELECT * FROM "{t}"', con) for t in C.TABLE_ORDER}
    finally:
        con.close()


def load_from_csv() -> dict[str, pd.DataFrame]:
    if C.EXPORT_DIR is None or not C.EXPORT_DIR.is_dir():
        raise FileNotFoundError("export_ETL tidak ditemukan")
    return {t: pd.read_csv(C.EXPORT_DIR / f"{t}.csv", encoding="utf-8-sig") for t in C.TABLE_ORDER}


def load_tables(source: str = "sqlite") -> dict[str, pd.DataFrame]:
    """source: 'mysql' | 'sqlite' | 'csv'. Jika sumber gagal, jatuh ke berikutnya dan dicatat di df.attrs['source']."""
    import mysql_db as M
    loaders = {"mysql": M.load_from_mysql, "sqlite": load_from_sqlite, "csv": load_from_csv}
    order = [source] + [s for s in ("mysql", "sqlite", "csv") if s != source]
    t, used, err = None, None, None
    for s in order:
        try:
            t, used = loaders[s](), s
            break
        except Exception as e:  # noqa: BLE001
            err = e
    if t is None:
        raise err
    for name, df in t.items():
        df.attrs["source"] = used
    return t


def check_schema(tables: dict[str, pd.DataFrame]) -> list[str]:
    """Kembalikan daftar masalah skema (kosong = sesuai Star Scheme kelompok)."""
    problems = []
    for name, cols in C.SCHEMA.items():
        if name not in tables:
            problems.append(f"tabel hilang: {name}")
        elif list(tables[name].columns) != cols:
            problems.append(f"{name}: kolom/urutan berbeda -> {list(tables[name].columns)}")
    return problems


def sales_context(tables: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Fakta penjualan + dimensi tanggal/geografi/produk (tanpa dim_customer: tidak ada relasinya)."""
    f, d, g, p = (tables[k] for k in ("fact_bike_sales", "dim_date", "dim_geography", "dim_product"))
    out = (f.merge(d[["date_key", "full_date", "year", "quarter", "month", "month_name", "date_level"]], on="date_key", how="left")
             .merge(g[["geography_key", "region", "country", "state"]], on="geography_key", how="left")
             .merge(p[["product_key", "product_category", "sub_category", "product"]], on="product_key", how="left"))
    return out


def survey_context(tables: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Respons survei (1 baris/responden) + dimensi. date_level=Year -> kolom year."""
    b, c, d, g = (tables[k] for k in ("fact_market_benchmark", "dim_customer", "dim_date", "dim_geography"))
    out = (b.merge(c, on="customer_key", how="left")
            .merge(d[["date_key", "year", "date_level"]], on="date_key", how="left")
            .merge(g[["geography_key", "region", "country", "state"]], on="geography_key", how="left"))
    return out


def industry_pairs(tables: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Satu nilai industri per pasangan (country, year) - hanya untuk metrik industri.
    Mengembalikan (pairs, konflik). Tidak ada tabel fisik baru; ini agregasi sementara."""
    s = survey_context(tables)
    agg = (s.groupby(["country", "year"])
             .agg(responden=("benchmark_key", "size"),
                  nilai_unik=("industry_market_value_usd", "nunique"),
                  growth_unik=("industry_yoy_growth_pct", "nunique"),
                  nilai_null=("industry_market_value_usd", lambda x: int(x.isna().sum())),
                  growth_null=("industry_yoy_growth_pct", lambda x: int(x.isna().sum())),
                  market_value_usd=("industry_market_value_usd", "first"),
                  yoy_growth_pct=("industry_yoy_growth_pct", "first"),
                  tingkat_pembelian=("purchased_bike", "mean"),
                  pembeli=("purchased_bike", "sum"))
             .reset_index())
    conflict = agg[(agg.nilai_unik != 1) | (agg.growth_unik != 1) | (agg.nilai_null > 0) | (agg.growth_null > 0)]
    pairs = agg.drop(columns=["nilai_unik", "growth_unik", "nilai_null", "growth_null"])
    if len(conflict):
        pairs.loc[pairs.set_index(["country", "year"]).index.isin(conflict.set_index(["country", "year"]).index),
                  ["market_value_usd", "yoy_growth_pct"]] = float("nan")   # tandai konflik, jangan pilih MAX
    return pairs, conflict


def sales_yearly_comparable(tables: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Penjualan per tahun dengan penanda tahun parsial (2014 & 2016 berhenti Juli)."""
    s = sales_context(tables)
    s = s[s.date_level == "Day"]
    y = s.groupby("year").agg(revenue=("revenue", "sum"), profit=("profit", "sum"),
                              kuantitas=("order_quantity", "sum"), baris=("sales_key", "size"),
                              bulan_terakhir=("month", "max")).reset_index()
    y["parsial"] = y["bulan_terakhir"] < 12
    return y
