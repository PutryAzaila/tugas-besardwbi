"""Perhitungan KPI (BSC Pelanggan) dari warehouse kelompok + skor model 03.

Semua fungsi membaca warehouse secara baca-saja dan menulis hanya ke DWBI_Lanjutan/output/.
Satu fungsi bersama dipakai oleh notebook 04, pipeline, dan dashboard Streamlit.
"""
from __future__ import annotations

import json
import math
from datetime import datetime

import numpy as np
import pandas as pd

import config as C
import load_dwh as L
import score_model as S

TIDAK_TERSEDIA = "Data Tidak Tersedia"
REPORTED_03 = {"accuracy": 0.655, "roc_auc": 0.7385}          # dari laporan 03 (keluaran lama)

# ---------------------------------------------------------------------------------------------
# Spesifikasi KPI (dipakai KPI_DEFINITION.md, sql/KPI_Queries.sql, dashboard)
# ---------------------------------------------------------------------------------------------
KPI_SPECS = [
    dict(id="K1", nama="Proporsi pembeli survei", jenis="KPI bisnis", satuan="%", arah="higher",
         definisi="Persentase responden survei yang membeli sepeda.",
         pembilang="Jumlah responden dengan purchased_bike = 1", penyebut="Jumlah responden (baris fact_market_benchmark)",
         grain="1 baris = 1 respons survei (responden unik per tahun terbukti)", periode="Tahun survei 2011-2016 (tahunan, date_level = Year)",
         sumber="fact_market_benchmark.purchased_bike; dim_date.year; dim_geography.country",
         dasar_target="Titik impas: separuh responden membeli (USULAN, belum disepakati kelompok)",
         rekomendasi_ya="Pertahankan pola sasaran; fokus pada pendalaman segmen berpotensi tinggi.",
         rekomendasi_tidak="Tingkat pembelian di bawah target: prioritaskan promosi pada segmen yang tingkat belinya tertinggi dan hindari promosi massal."),
    dict(id="K2", nama="Kesenjangan tingkat pembelian antar kelompok umur", jenis="KPI bisnis", satuan="poin persentase", arah="lower",
         definisi="Selisih tingkat pembelian tertinggi dan terendah antar kelompok umur (hanya kelompok dengan n >= 30).",
         pembilang="Tingkat pembelian kelompok tertinggi - kelompok terendah", penyebut="Responden per kelompok umur",
         grain="1 baris = 1 respons survei, dikelompokkan menurut dim_customer.age_group", periode="Tahun survei 2011-2016",
         sumber="fact_market_benchmark.purchased_bike; dim_customer.age_group",
         dasar_target="Selisih <= 10 poin persentase dianggap kelompok relatif seimbang (USULAN)",
         rekomendasi_ya="Kelompok umur relatif seimbang; satu pesan promosi umum masih memadai.",
         rekomendasi_tidak="Kesenjangan besar: sesuaikan pesan promosi menurut kelompok umur dan alokasikan anggaran ke kelompok dengan tingkat beli lebih tinggi."),
    dict(id="K3", nama="Tingkat pembelian segmen prioritas", jenis="KPI bisnis", satuan="%", arah="higher",
         definisi=f"Tingkat pembelian responden segmen prioritas, yaitu income >= {C.PRIORITY_INCOME_MIN} (satuan data kelompok, kemungkinan ribu USD; belum terverifikasi).",
         pembilang="Pembeli pada segmen prioritas", penyebut="Responden pada segmen prioritas",
         grain="1 baris = 1 respons survei", periode="Tahun survei 2011-2016",
         sumber="fact_market_benchmark.purchased_bike; dim_customer.income",
         dasar_target="Tingkat umum target (50%) + 5 poin; segmen prioritas ditentukan sebelum melihat hasil (USULAN)",
         rekomendasi_ya="Segmen prioritas layak dipertahankan sebagai sasaran promosi utama.",
         rekomendasi_tidak="Segmen prioritas belum lebih responsif dari target: tinjau definisi segmen dan uji segmen lain sebelum menambah anggaran."),
    dict(id="K4", nama="Lift 20% skor tertinggi", jenis="KPI bisnis (prediktif)", satuan="kali (x)", arah="higher",
         definisi="Tingkat pembelian aktual pada 20% skor tertinggi dibagi tingkat pembelian aktual seluruh data uji. Setara dengan proporsi pembeli yang terjangkau = 0,2 x lift.",
         pembilang="Tingkat pembelian aktual 20% skor tertinggi (data uji)", penyebut="Tingkat pembelian aktual seluruh data uji",
         grain="1 baris = 1 respons survei pada data uji (200 responden)", periode="Data uji 03 (split terverifikasi lewat reproduksi)",
         sumber="Skor model 03 (output/predictions); fact_market_benchmark.purchased_bike",
         dasar_target="Lift acak = 1,0; minimal 1,25 agar pemilihan sasaran berbasis model layak (USULAN)",
         rekomendasi_ya="Gunakan skor model untuk mengurutkan prospek, hubungi 20% teratas lebih dulu.",
         rekomendasi_tidak="Model belum cukup mengungguli pemilihan acak pada 20% teratas: jangan jadikan skor satu-satunya dasar; validasi silang dahulu."),
    dict(id="K5", nama="Perkiraan tingkat pembelian 20% prospek teratas", jenis="KPI bisnis (prediktif)", satuan="%", arah="higher",
         definisi="Rata-rata probabilitas pembelian terkalibrasi (keluaran Logistic Regression) pada 20% skor tertinggi di data uji.",
         pembilang="Jumlah probabilitas pembelian 20% skor tertinggi", penyebut="Jumlah responden 20% skor tertinggi",
         grain="1 baris = 1 respons survei pada data uji", periode="Data uji 03",
         sumber="Skor model 03 (output/predictions)",
         dasar_target="Sama dengan K3: 50% + 5 poin (USULAN). Ini perkiraan, bukan hasil kampanye; kalibrasi dilaporkan terpisah.",
         rekomendasi_ya="Perkiraan respons pada daftar sasaran memadai; lanjutkan uji coba kecil untuk membuktikan dampak.",
         rekomendasi_tidak="Perkiraan respons pada daftar sasaran di bawah target: perkecil daftar atau tambah fitur sebelum dipakai untuk keputusan anggaran."),
    dict(id="C1", nama="Margin laba penjualan (konteks)", jenis="Indikator konteks penjualan", satuan="%", arah="higher",
         definisi="Total profit dibagi total revenue (rasio total, bukan rata-rata harga satuan), dibandingkan periode pembanding yang setara.",
         pembilang="SUM(profit)", penyebut="SUM(revenue)",
         grain="1 baris = 1 baris penjualan bersih (deduplikasi; order_id tidak tersedia)", periode="Bulan yang sama pada tahun terpilih dan tahun sebelumnya",
         sumber="fact_bike_sales.profit, revenue; dim_date.year, month",
         dasar_target="Margin periode pembanding yang setara (bukan angka tetap)",
         rekomendasi_ya="Margin terjaga; pertumbuhan penjualan tidak mengorbankan profitabilitas.",
         rekomendasi_tidak="Margin turun dibanding periode setara: periksa bauran produk dan diskon."),
    dict(id="C2", nama="Pertumbuhan penjualan YoY setara bulan (konteks)", jenis="Indikator konteks penjualan", satuan="%", arah="higher",
         definisi="Pertumbuhan revenue tahun terpilih dibanding tahun sebelumnya pada bulan yang sama (like-for-like). 2014 dan 2016 hanya sampai Juli.",
         pembilang="Revenue periode ini - revenue periode pembanding", penyebut="Revenue periode pembanding",
         grain="1 baris = 1 baris penjualan bersih", periode="Januari sampai bulan terakhir yang tersedia pada tahun terpilih",
         sumber="fact_bike_sales.revenue; dim_date.year, month",
         dasar_target="Tidak turun (>= 0%) terhadap periode pembanding setara",
         rekomendasi_ya="Penjualan tumbuh pada periode setara; cek apakah ditopang bauran produk tertentu.",
         rekomendasi_tidak="Penjualan turun pada periode setara: telaah produk dan negara penyumbang penurunan."),
]
SPEC = {k["id"]: k for k in KPI_SPECS}


# ---------------------------------------------------------------------------------------------
# Utilitas
# ---------------------------------------------------------------------------------------------
def wilson(k: float, n: float, z: float = 1.96) -> tuple[float, float]:
    if not n:
        return (math.nan, math.nan)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - h) / d, (c + h) / d)


def _status(actual, target, arah, ok_n=True) -> str:
    if actual is None or (isinstance(actual, float) and math.isnan(actual)) or target is None or not ok_n:
        return TIDAK_TERSEDIA
    ok = actual >= target if arah == "higher" else actual <= target
    return "Tercapai" if ok else "Tidak Tercapai"


# ---------------------------------------------------------------------------------------------
# Skor model 03
# ---------------------------------------------------------------------------------------------
def build_scores(tables: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, dict]:
    """Skor probabilitas per responden + label split. Mengembalikan (skor, info_verifikasi)."""
    from sklearn.metrics import accuracy_score, roc_auc_score
    from sklearn.model_selection import train_test_split

    surv = L.survey_context(tables).sort_values("benchmark_key").reset_index(drop=True)
    info = {"model": S.MODEL_VERSION, "split_rule": f"train_test_split(test_size={C.TEST_SIZE}, random_state={C.RANDOM_STATE}, stratify=purchased_bike), urutan benchmark_key",
            "key_unique": bool(surv.customer_key.is_unique and surv.customer_id.is_unique),
            "reported_03": REPORTED_03}
    p = S.extract_params()
    info.update(joblib_sha256=p.sha256, sklearn_pickle_version=p.sklearn_version)
    surv["score"] = S.predict_proba(S.to_model_frame(surv), p)
    y = surv.purchased_bike.to_numpy()
    idx = np.arange(len(surv))
    tr, te = train_test_split(idx, test_size=C.TEST_SIZE, random_state=C.RANDOM_STATE, stratify=y)
    surv["split"] = "latih"
    surv.loc[te, "split"] = "uji"
    t = surv[surv.split == "uji"]
    acc = float(accuracy_score(t.purchased_bike, t.score >= 0.5))
    auc = float(roc_auc_score(t.purchased_bike, t.score))
    info.update(test_accuracy_reproduced=acc, test_auc_reproduced=auc,
                split_verified=bool(abs(acc - REPORTED_03["accuracy"]) < 0.0006 and abs(auc - REPORTED_03["roc_auc"]) < 0.0006),
                n_train=int((surv.split == "latih").sum()), n_test=int((surv.split == "uji").sum()))
    if not info["split_verified"]:
        surv["split"] = "tidak_diketahui"
    surv["score_type"] = surv.split.map({"latih": "skor data latih", "uji": "skor data uji",
                                        "tidak_diketahui": "tidak dapat dinilai"})
    cols = ["benchmark_key", "customer_key", "customer_id", "purchased_bike", "score", "split", "score_type", "year", "country",
            "age_group", "gender", "income"]
    return surv[cols], info


# ---------------------------------------------------------------------------------------------
# Filter
# ---------------------------------------------------------------------------------------------
def apply_survey_filter(df: pd.DataFrame, country=None, year=None, segment: dict | None = None) -> pd.DataFrame:
    out = df
    if country:
        out = out[out.country.isin([country] if isinstance(country, str) else list(country))]
    if year:
        out = out[out.year.isin([year] if np.isscalar(year) else list(year))]
    for col, vals in (segment or {}).items():
        out = out[out[col].isin(vals if isinstance(vals, (list, tuple, set)) else [vals])]
    return out


def rate(df: pd.DataFrame) -> tuple[float, int, int]:
    n = len(df)
    k = int(df.purchased_bike.sum())
    return (k / n if n else math.nan, k, n)


def top_fraction(scored: pd.DataFrame, frac: float = C.TOP_FRACTION) -> pd.DataFrame:
    n_top = math.ceil(frac * len(scored))
    return scored.sort_values(["score", "customer_key"], ascending=[False, True]).head(n_top)


# ---------------------------------------------------------------------------------------------
# KPI
# ---------------------------------------------------------------------------------------------
def sales_like_for_like(tables, country=None, year=None) -> dict:
    s = L.sales_context(tables)
    s = s[s.date_level == "Day"]
    if country:
        s = s[s.country.isin([country] if isinstance(country, str) else list(country))]
    years = sorted(s.year.unique())
    y = year or (max(years) if years else None)
    if y is None or (y - 1) not in years:
        return dict(year=y, ok=False)
    last_m = int(s[s.year == y].month.max())
    cur, prev = s[(s.year == y) & (s.month <= last_m)], s[(s.year == y - 1) & (s.month <= last_m)]
    full_prev = s[s.year == y - 1]
    return dict(year=y, ok=bool(len(cur) and len(prev) and prev.revenue.sum() != 0), last_month=last_m,
                rev_cur=float(cur.revenue.sum()), rev_prev=float(prev.revenue.sum()), rev_prev_full=float(full_prev.revenue.sum()),
                profit_cur=float(cur.profit.sum()), profit_prev=float(prev.profit.sum()),
                n_cur=len(cur), n_prev=len(prev))


def compute_kpis(tables, scores, country=None, year=None, segment=None) -> pd.DataFrame:
    """Hitung semua KPI secara dinamis. Setiap baris: aktual, target, gap, status, rekomendasi."""
    surv = apply_survey_filter(scores, country, year, segment)
    rows = []

    def add(kid, actual, target, n, extra=None, ok_n=True, ci=(math.nan, math.nan), catatan=""):
        sp = SPEC[kid]
        st = _status(actual, target, sp["arah"], ok_n)
        gap = (actual - target) if (st != TIDAK_TERSEDIA) else math.nan
        rek = sp["rekomendasi_ya"] if st == "Tercapai" else (sp["rekomendasi_tidak"] if st == "Tidak Tercapai"
              else "Data tidak memadai untuk filter ini; longgarkan filter atau gunakan periode lebih luas.")
        rows.append(dict(kpi_id=kid, kpi=sp["nama"], jenis=sp["jenis"], satuan=sp["satuan"], aktual=actual, target=target, gap=gap,
                         arah="lebih besar lebih baik" if sp["arah"] == "higher" else "lebih kecil lebih baik",
                         status=st, n=n, ci_low=ci[0], ci_high=ci[1], target_status="USULAN", dasar_target=sp["dasar_target"],
                         rekomendasi=rek, catatan=catatan, **(extra or {})))

    # K1
    r, k, n = rate(surv)
    add("K1", r * 100 if n else math.nan, C.TARGETS["K1"] * 100, n, ok_n=n >= C.MIN_N_RATE, ci=tuple(x * 100 for x in wilson(k, n)),
        catatan=f"{k} pembeli dari {n} responden")
    # K2
    grp = surv.groupby("age_group").purchased_bike.agg(["mean", "size"])
    grp = grp[grp["size"] >= C.MIN_N_RATE]
    if len(grp) >= 2:
        gap = (grp["mean"].max() - grp["mean"].min()) * 100
        add("K2", gap, C.TARGETS["K2"], int(grp["size"].sum()),
            catatan=f"tertinggi {grp['mean'].idxmax()} ({grp['mean'].max()*100:.1f}%), terendah {grp['mean'].idxmin()} ({grp['mean'].min()*100:.1f}%); kelompok n>=30: {len(grp)}")
    else:
        add("K2", math.nan, C.TARGETS["K2"], int(grp["size"].sum()) if len(grp) else 0, ok_n=False, catatan="kurang dari 2 kelompok umur dengan n>=30")
    # K3
    pri = surv[surv.income >= C.PRIORITY_INCOME_MIN]
    r3, k3, n3 = rate(pri)
    add("K3", r3 * 100 if n3 else math.nan, C.TARGETS["K3"] * 100, n3, ok_n=n3 >= C.MIN_N_RATE, ci=tuple(x * 100 for x in wilson(k3, n3)),
        catatan=f"{k3} pembeli dari {n3} responden segmen prioritas (income >= {C.PRIORITY_INCOME_MIN})")
    # K4, K5 (hanya data uji dengan split terverifikasi)
    test = surv[surv.split == "uji"]
    ok_s = len(test) >= C.MIN_N_SCORE and test.purchased_bike.sum() > 0
    if ok_s:
        top = top_fraction(test)
        base = test.purchased_bike.mean()
        lift = top.purchased_bike.mean() / base
        cap = top.purchased_bike.sum() / test.purchased_bike.sum()
        add("K4", lift, C.TARGETS["K4"], len(test), extra=dict(capture_top20=cap),
            catatan=f"top {len(top)} dari {len(test)} uji; pembeli terjangkau {top.purchased_bike.sum()}/{int(test.purchased_bike.sum())} = {cap*100:.1f}% (acak 20%)")
        add("K5", top.score.mean() * 100, C.TARGETS["K5"] * 100, len(top),
            catatan=f"rata-rata probabilitas top-20% = {top.score.mean()*100:.1f}%; aktual top-20% = {top.purchased_bike.mean()*100:.1f}%; rata-rata probabilitas uji {test.score.mean()*100:.1f}% vs aktual {base*100:.1f}%")
    else:
        for kid in ("K4", "K5"):
            add(kid, math.nan, C.TARGETS[kid] * (100 if kid == "K5" else 1), len(test), ok_n=False,
                catatan="data uji tidak memadai atau split tidak terverifikasi")
    # C1, C2 (transaksi; filter segmen tidak berlaku pada penjualan)
    lf = sales_like_for_like(tables, country, year[0] if (year is not None and not np.isscalar(year)) else year)
    if lf["ok"]:
        m_cur, m_prev = lf["profit_cur"] / lf["rev_cur"] * 100, lf["profit_prev"] / lf["rev_prev"] * 100
        add("C1", m_cur, m_prev, lf["n_cur"], catatan=f"{lf['year']} Jan-{lf['last_month']:02d} vs {lf['year']-1} periode sama; segmen pelanggan tidak berlaku pada penjualan")
        g = (lf["rev_cur"] / lf["rev_prev"] - 1) * 100
        add("C2", g, C.TARGETS["C2"] * 100, lf["n_cur"],
            catatan=f"{lf['rev_cur']:,.0f} vs {lf['rev_prev']:,.0f} (Jan-{lf['last_month']:02d}); BUKAN vs setahun penuh {lf['rev_prev_full']:,.0f}")
    else:
        add("C1", math.nan, None, 0, ok_n=False, catatan="tidak ada tahun pembanding")
        add("C2", math.nan, 0.0, 0, ok_n=False, catatan="tidak ada tahun pembanding")
    out = pd.DataFrame(rows)
    out["dihitung_pada"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return out


# ---------------------------------------------------------------------------------------------
# Analisis pendukung
# ---------------------------------------------------------------------------------------------
def segment_rates(scores: pd.DataFrame, tables) -> pd.DataFrame:
    s = L.survey_context(tables)
    s = s.assign(income_band=pd.cut(s.income, [0, 30, 60, 90, 1e9], right=False, labels=["<30", "30-59", "60-89", ">=90"]).astype(str),
                 cars_band=s.cars.clip(upper=3).astype(int).astype(str).replace({"3": "3+"}),
                 children_band=s.children.clip(upper=3).astype(int).astype(str).replace({"3": "3+"}))
    base_rate = s.purchased_bike.mean()
    rows = []
    for col in ["age_group", "gender", "income_band", "marital_status", "home_owner", "education", "occupation",
                "cars_band", "children_band", "commute_distance", "region", "country", "year"]:
        for v, g in s.groupby(col):
            n, k = len(g), int(g.purchased_bike.sum())
            lo, hi = wilson(k, n)
            rows.append(dict(dimensi=col, segmen=str(v), n=n, pembeli=k, tingkat_pembelian_pct=k / n * 100,
                             ci_low_pct=lo * 100, ci_high_pct=hi * 100,
                             selisih_vs_umum_poin=(k / n - base_rate) * 100, memadai=n >= C.MIN_N_RATE))
    return pd.DataFrame(rows)


def _boot_lift(test: pd.DataFrame, b: int = 2000) -> list:
    """Interval bootstrap 95% untuk lift 20% teratas (sampel uji kecil -> tidak pasti)."""
    rng = np.random.default_rng(C.RANDOM_STATE)
    vals = []
    for _ in range(b):
        s = test.sample(len(test), replace=True, random_state=int(rng.integers(1e9)))
        if s.purchased_bike.sum() == 0:
            continue
        vals.append(top_fraction(s).purchased_bike.mean() / s.purchased_bike.mean())
    return [float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))] if vals else [math.nan, math.nan]


def model_metrics(scores: pd.DataFrame, info: dict) -> tuple[dict, pd.DataFrame, pd.DataFrame]:
    from sklearn.metrics import (accuracy_score, brier_score_loss, confusion_matrix, f1_score, precision_score,
                                 recall_score, roc_auc_score)
    t = scores[scores.split == "uji"]
    tr = scores[scores.split == "latih"]
    m = dict(info)
    if len(t):
        pred = (t.score >= 0.5).astype(int)
        cm = confusion_matrix(t.purchased_bike, pred)
        m.update(test_n=len(t), test_accuracy=float(accuracy_score(t.purchased_bike, pred)), test_roc_auc=float(roc_auc_score(t.purchased_bike, t.score)),
                 test_precision=float(precision_score(t.purchased_bike, pred)), test_recall=float(recall_score(t.purchased_bike, pred)),
                 test_f1=float(f1_score(t.purchased_bike, pred)), test_brier=float(brier_score_loss(t.purchased_bike, t.score)),
                 test_confusion_tn_fp_fn_tp=[int(x) for x in cm.ravel()], test_base_rate=float(t.purchased_bike.mean()),
                 test_majority_baseline=float(max(t.purchased_bike.mean(), 1 - t.purchased_bike.mean())),
                 train_accuracy=float(accuracy_score(tr.purchased_bike, tr.score >= 0.5)), train_roc_auc=float(roc_auc_score(tr.purchased_bike, tr.score)),
                 lift_top20_bootstrap_ci95=_boot_lift(t),
                 catatan_penting="Metrik latih ditampilkan hanya untuk memeriksa overfit; JANGAN dipakai menilai kemampuan prediktif.")
        t = t.assign(rank=t.score.rank(ascending=False, method="first"))
        t = t.assign(desil=pd.qcut(t["rank"], 10, labels=list(range(1, 11))))
        lt = (t.groupby("desil", observed=True).agg(n=("score", "size"), pembeli=("purchased_bike", "sum"), rata_skor=("score", "mean")).reset_index())
        lt["tingkat_aktual"] = lt.pembeli / lt.n
        lt["lift_vs_rata2"] = lt.tingkat_aktual / t.purchased_bike.mean()
        lt["pembeli_kumulatif_pct"] = lt.pembeli.cumsum() / lt.pembeli.sum() * 100
        lt["populasi_kumulatif_pct"] = lt.n.cumsum() / lt.n.sum() * 100
        t = t.assign(bin=pd.cut(t.score, [0, .3, .4, .5, .6, .7, 1.0], include_lowest=True))
        cal = (t.groupby("bin", observed=True).agg(n=("score", "size"), rata_prediksi=("score", "mean"), rate_aktual=("purchased_bike", "mean")).reset_index())
        cal["bin"] = cal["bin"].astype(str)
    else:
        lt, cal = pd.DataFrame(), pd.DataFrame()
    return m, lt, cal


def sales_analysis(tables) -> dict[str, pd.DataFrame]:
    s = L.sales_context(tables)
    s = s[s.date_level == "Day"]
    yearly = L.sales_yearly_comparable(tables)
    yearly["margin_pct"] = yearly.profit / yearly.revenue * 100
    # like-for-like Jan-Jul
    rows = []
    for y in sorted(s.year.unique()):
        lf = sales_like_for_like(tables, None, y)
        if lf.get("ok"):
            rows.append(dict(tahun=y, bulan_sampai=lf["last_month"], revenue_periode=lf["rev_cur"], revenue_pembanding_setara=lf["rev_prev"],
                             yoy_setara_pct=(lf["rev_cur"] / lf["rev_prev"] - 1) * 100, revenue_pembanding_tahun_penuh=lf["rev_prev_full"],
                             yoy_vs_tahun_penuh_pct_MENYESATKAN=(lf["rev_cur"] / lf["rev_prev_full"] - 1) * 100))
    lfl = pd.DataFrame(rows)
    # YoY setara bulan per kategori produk: menunjukkan pergeseran komposisi (Accessories/Clothing baru ada sejak 2013)
    rc = []
    for y in sorted(s.year.unique())[1:]:
        lm = int(s[s.year == y].month.max())
        for cat, g in s[s.month <= lm].groupby("product_category"):
            cur, prev = g[g.year == y].revenue.sum(), g[g.year == y - 1].revenue.sum()
            rc.append(dict(tahun=y, bulan_sampai=lm, product_category=cat, revenue_periode=cur, revenue_pembanding=prev,
                           yoy_setara_pct=(cur / prev - 1) * 100 if prev else math.nan))
    lfl_cat = pd.DataFrame(rc)
    mix =s.groupby(["year", "product_category"]).revenue.sum().reset_index()
    mix["pangsa_pct"] = mix.revenue / mix.groupby("year").revenue.transform("sum") * 100
    jj = s[s.month <= C.PARTIAL_YEAR_MAX_MONTH].groupby(["year", "product_category"]).revenue.sum().reset_index()
    jj["pangsa_jan_jul_pct"] = jj.revenue / jj.groupby("year").revenue.transform("sum") * 100
    prod = (s.groupby(["product_category"]).agg(revenue=("revenue", "sum"), profit=("profit", "sum"), kuantitas=("order_quantity", "sum")).reset_index())
    prod["margin_pct"] = prod.profit / prod.revenue * 100
    prod["pangsa_revenue_pct"] = prod.revenue / prod.revenue.sum() * 100
    ctry = (s.groupby("country").agg(revenue=("revenue", "sum"), profit=("profit", "sum"), kuantitas=("order_quantity", "sum")).reset_index())
    ctry["margin_pct"] = ctry.profit / ctry.revenue * 100
    pairs, conflict = L.industry_pairs(tables)
    sc = s.groupby(["country", "year"]).revenue.sum().reset_index()
    full_months = s.groupby("year").month.max().rename("bulan_terakhir").reset_index()
    ivs = pairs.merge(sc, on=["country", "year"], how="left").merge(full_months, on="year", how="left")
    ivs["tahun_penuh"] = ivs.bulan_terakhir == 12
    ivs = ivs.sort_values(["country", "year"])
    ivs["yoy_penjualan_pct"] = ivs.groupby("country").revenue.pct_change() * 100
    ivs.loc[~ivs.tahun_penuh | ~ivs.groupby("country").tahun_penuh.shift(1).fillna(False).astype(bool), "yoy_penjualan_pct"] = math.nan
    ivs = ivs.rename(columns={"revenue": "revenue_penjualan"})
    return dict(sales_yearly=yearly, sales_like_for_like=lfl, sales_like_for_like_by_category=lfl_cat, product_mix_by_year=mix, product_mix_jan_jul=jj,
                product_summary=prod, country_summary=ctry, industry_pairs=pairs, industry_vs_sales=ivs,
                industry_conflicts=conflict)


# ---------------------------------------------------------------------------------------------
# Ekspor
# ---------------------------------------------------------------------------------------------
def _write(df: pd.DataFrame, path):
    C.assert_safe_write(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False, encoding="utf-8-sig")


def export_all(source: str = "sqlite") -> dict:
    """Hitung semua keluaran dan tulis ke output/. Mengembalikan ringkasan untuk dicatat."""
    C.ensure_write_dirs()
    tables = L.load_tables(source)
    problems = L.check_schema(tables)
    if problems:
        raise RuntimeError("Skema tidak sesuai Star Scheme kelompok: " + "; ".join(problems))
    scores, info = build_scores(tables)
    kpis = compute_kpis(tables, scores)
    seg = segment_rates(scores, tables)
    metrics, lift, cal = model_metrics(scores, info)
    sa = sales_analysis(tables)

    # skor: 1 baris per responden; customer_id sengaja tidak dituliskan
    _write(scores.drop(columns=["customer_id"]).assign(model=S.MODEL_VERSION), C.PRED_DIR / "scores_per_respondent.csv")
    _write(scores[scores.split == "uji"].drop(columns=["customer_id"]), C.PRED_DIR / "scores_test_only.csv")
    _write(pd.DataFrame({"customer_key": [], "score": []}), C.PRED_DIR / "scoring_input_format_template.csv")
    _write(kpis, C.KPI_DIR / "kpi_summary.csv")
    _write(seg, C.KPI_DIR / "segment_rates.csv")
    _write(lift, C.KPI_DIR / "model_lift_deciles_test.csv")
    _write(cal, C.KPI_DIR / "model_calibration_test.csv")
    for k, v in sa.items():
        _write(v, C.KPI_DIR / f"{k}.csv")
    (C.KPI_DIR / "model_metrics.json").write_text(json.dumps(metrics, indent=2, ensure_ascii=False, default=str), encoding="utf-8")

    # kpi per negara dan tahun (untuk uji filter)
    grid = []
    for ctry in [None] + sorted(tables["dim_geography"].country.unique()):
        for yr in [None] + sorted(scores.year.unique()):
            k = compute_kpis(tables, scores, country=ctry, year=yr)
            k.insert(0, "filter_tahun", yr if yr else "Semua")
            k.insert(0, "filter_negara", ctry if ctry else "Semua")
            grid.append(k)
    grid = pd.concat(grid)
    _write(grid, C.KPI_DIR / "kpi_by_country_year.csv")

    return dict(kpis=kpis, metrics=metrics, scores=scores, tables_source=tables["fact_bike_sales"].attrs.get("source"))


if __name__ == "__main__":
    r = export_all()
    pd.set_option("display.width", 250, "display.max_colwidth", 90)
    print(r["kpis"][["kpi_id", "kpi", "aktual", "target", "gap", "status", "n", "catatan"]].to_string())
