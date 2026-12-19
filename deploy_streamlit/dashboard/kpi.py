"""Lapisan data dashboard: memakai fungsi bersama di scripts/ (definisi KPI yang sama dengan notebook 04 dan pipeline).

Tidak melatih model. Skor dibaca dari output/predictions/ bila ada; jika tidak, dihitung dari parameter
model 03 lewat unpickler allowlist (inferensi saja). Warehouse dibaca baca-saja.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import calculate_kpi as K  # noqa: E402
import config as C  # noqa: E402
import load_dwh as L  # noqa: E402

TIDAK_TERSEDIA = K.TIDAK_TERSEDIA


def load_context(source: str = "sqlite"):
    """Kembalikan (tables, scores, info, sumber_dipakai)."""
    tables = L.load_tables(source)
    used = tables["fact_bike_sales"].attrs.get("source", source)
    scores, info = K.build_scores(tables)
    return tables, scores, info, used


def kpi_table(tables, scores, country=None, year=None, segment=None) -> pd.DataFrame:
    return K.compute_kpis(tables, scores, country=country, year=year, segment=segment)


def segment_table(scores, tables) -> pd.DataFrame:
    return K.segment_rates(scores, tables)


def sales_tables(tables) -> dict:
    return K.sales_analysis(tables)


def metrics(scores, info):
    return K.model_metrics(scores, info)


def filter_sales(tables, country=None, year=None, categories=None) -> pd.DataFrame:
    s = L.sales_context(tables)
    s = s[s.date_level == "Day"]
    if country:
        s = s[s.country == country]
    if year:
        s = s[s.year == year]
    if categories:
        s = s[s.product_category.isin(categories)]
    return s


# ---------------------------------------------------------------------------------------------
# Prediksi interaktif (inferensi model 03; tidak ada pelatihan)
# ---------------------------------------------------------------------------------------------
import numpy as np  # noqa: E402
import score_model as S  # noqa: E402

LABEL_FITUR = {"age": "Umur", "income": "Income", "children": "Jumlah anak", "cars": "Jumlah mobil",
               "year": "Tahun survei", "industry_market_value_usd": "Nilai pasar industri",
               "industry_yoy_growth_pct": "Pertumbuhan industri (YoY)", "gender": "Gender",
               "marital_status": "Status pernikahan", "education": "Pendidikan", "occupation": "Pekerjaan",
               "home_owner": "Punya rumah", "commute_distance": "Jarak komuter", "region": "Wilayah", "country": "Negara"}


def model_params():
    return S.extract_params()


def model_options(tables, p):
    """Pilihan isian simulasi: kategori dari model, rentang numerik dari data survei, pemetaan negara -> wilayah dan nilai industri."""
    surv = L.survey_context(tables)
    pairs, _ = L.industry_pairs(tables)
    opsi = {c: sorted(map(str, cats)) for c, cats in zip(p.cat_cols, p.categories)}
    rentang = {c: (float(surv[c].min()), float(surv[c].max())) for c in ["age", "income", "children", "cars", "year"]}
    region = surv.groupby("country").region.first().to_dict()
    return opsi, rentang, region, pairs


def industry_for(pairs, country, year):
    """Nilai industri untuk pasangan negara-tahun; bila tidak ada, rata-rata negara itu, lalu rata-rata semua."""
    m = pairs[(pairs.country == country) & (pairs.year == year)]
    if len(m):
        return float(m.market_value_usd.iloc[0]), float(m.yoy_growth_pct.iloc[0]), "pasangan negara-tahun"
    m = pairs[pairs.country == country]
    if len(m):
        return float(m.market_value_usd.mean()), float(m.yoy_growth_pct.mean()), "rata-rata negara"
    return float(pairs.market_value_usd.mean()), float(pairs.yoy_growth_pct.mean()), "rata-rata semua negara"


def predict_one(p, row: dict):
    """Probabilitas membeli untuk satu profil + kontribusi tiap faktor (satuan logit) terhadap skor."""
    f = pd.DataFrame([row])
    prob = float(S.predict_proba(f, p)[0])
    z_num = (f[p.num_cols].to_numpy(float)[0] - p.mean) / p.scale
    kontribusi = {c: float(z * w) for c, z, w in zip(p.num_cols, z_num, p.coef[:len(p.num_cols)])}
    k = len(p.num_cols)
    for col, cats in zip(p.cat_cols, p.categories):
        w = p.coef[k:k + len(cats)]
        kontribusi[col] = float(sum(wi for c, wi in zip(cats, w) if c == row[col]))
        k += len(cats)
    kt = pd.DataFrame({"faktor": [LABEL_FITUR.get(c, c) for c in kontribusi], "kontribusi": list(kontribusi.values())})
    return prob, kt.sort_values("kontribusi", key=abs, ascending=False).reset_index(drop=True)


def coef_table(p) -> pd.DataFrame:
    """Koefisien model per fitur. Numerik sudah distandarkan: efeknya per kenaikan 1 simpangan baku."""
    nama = [LABEL_FITUR.get(c, c) + " (per +1 SD)" for c in p.num_cols]
    for col, cats in zip(p.cat_cols, p.categories):
        nama += [f"{LABEL_FITUR.get(col, col)} = {c}" for c in cats]
    assert len(nama) == len(p.coef)
    t = pd.DataFrame({"faktor": nama, "koefisien": p.coef})
    t["odds_ratio"] = np.exp(t.koefisien)
    return t
