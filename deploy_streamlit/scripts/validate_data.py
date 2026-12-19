"""Validasi warehouse kelompok, skor, KPI, konsistensi SQL/Python, filter dan keamanan sumber.

Setiap uji: id, kelompok, uji, expected, actual, status (PASS/FAIL/NOT TESTED), bukti.
Tidak ada uji yang dinyatakan PASS bila alatnya tidak dijalankan.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

import calculate_kpi as K
import config as C
import load_dwh as L

PASS, FAIL, NT = "PASS", "FAIL", "NOT TESTED"


class Recorder:
    def __init__(self):
        self.rows = []

    def add(self, grup, uji, expected, actual, ok, bukti="", status=None):
        self.rows.append(dict(id=f"T{len(self.rows)+1:03d}", kelompok=grup, uji=uji, expected=str(expected), actual=str(actual),
                              status=status or (PASS if ok else FAIL), bukti=bukti))

    def not_tested(self, grup, uji, alasan):
        self.add(grup, uji, "-", "-", False, alasan, status=NT)

    def df(self):
        return pd.DataFrame(self.rows)


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest().upper()


def source_files() -> list[Path]:
    out = []
    scope = C.GROUP_DIR if (os.environ.get("DWBI_HASH_GROUP_ONLY") and C.GROUP_DIR) else C.ROOT_DIR   # Colab: hanya folder kelompok
    for p in scope.rglob("*"):
        if p.is_file() and not any(x in p.parts for x in (".venv", "__pycache__", "DWBI_Lanjutan")):
            out.append(p)
    return out


def source_hash_manifest() -> pd.DataFrame:
    rows = [dict(path=str(p.relative_to(C.ROOT_DIR)), bytes=p.stat().st_size, sha256=sha256(p)) for p in sorted(source_files())]
    return pd.DataFrame(rows)


def check_source_integrity(rec: Recorder):
    before = C.MANIFEST_DIR / "source_hash_before.csv"
    if not before.exists():
        rec.not_tested("Keamanan sumber", "Hash sumber sebelum vs sesudah", "source_hash_before.csv tidak ada")
        return
    b = pd.read_csv(before)[["path", "bytes", "sha256"]]
    a = source_hash_manifest()
    m = b.merge(a, on="path", how="outer", suffixes=("_before", "_after"), indicator=True)
    bad = m[(m._merge != "both") | (m.sha256_before != m.sha256_after)]
    C.ensure_write_dirs()
    a.to_csv(C.VAL_DIR / "source_hash_after.csv", index=False)
    rec.add("Keamanan sumber", "Hash SHA-256 seluruh file sumber tidak berubah", f"{len(b)} file identik", f"{len(a)} file; berbeda/hilang/baru: {len(bad)}",
            len(bad) == 0, "; ".join(bad.path.head(5)) if len(bad) else "source_hash_before.csv vs source_hash_after.csv")
    in_group = [p for p in (C.GROUP_DIR.rglob("*") if C.GROUP_DIR else []) if p.is_file() and p.suffix in (".db-wal", ".db-shm", ".db-journal", ".pyc", ".log")]
    rec.add("Keamanan sumber", "Tidak ada file baru (wal/shm/journal/pyc/log) di folder kelompok", 0, len(in_group), not in_group)


def sql_blocks() -> dict[str, str]:
    txt = (C.WORK_DIR / "sql" / "KPI_Queries.sql").read_text(encoding="utf-8")
    blocks = {}
    for m in re.finditer(r"-- @(\w+)\n(.*?)(?=\n-- @|\Z)", txt, re.S):
        sql = "\n".join(l for l in m.group(2).splitlines() if not l.strip().startswith("--")).strip().rstrip(";")
        blocks[m.group(1)] = sql
    return blocks


def run(source: str = "sqlite") -> pd.DataFrame:
    rec = Recorder()
    T = L.load_tables(source)

    # ---------------------------------------------------------------- skema dan relasi
    prob = L.check_schema(T)
    rec.add("Skema", "Enam tabel dengan nama, urutan kolom sama dengan Star Scheme kelompok", "tanpa masalah", prob or "tanpa masalah", not prob)
    rec.add("Skema", "Jumlah tabel = 6 (4 dimensi + 2 fakta)", 6, len(T), len(T) == 6)
    rec.add("Skema", "Jumlah relasi FK = 6", 6, len(C.FOREIGN_KEYS), len(C.FOREIGN_KEYS) == 6)
    # DDL MySQL kelompok: kolom sama
    if C.DDL_MYSQL is not None and C.DDL_MYSQL.exists():
        ddl = C.DDL_MYSQL.read_text(encoding="utf-8")
        ok_ddl, detail = True, []
        for t, cols in C.SCHEMA.items():
            body = re.search(rf"CREATE TABLE `{t}` \((.*?)\) ENGINE", ddl, re.S).group(1)
            dcols = re.findall(r"^\s*`(\w+)`\s+[A-Z]", body, re.M)
            if dcols != cols:
                ok_ddl = False; detail.append(t)
        rec.add("Skema", "Kolom dan urutan DDL MySQL kelompok = skema acuan", "6 tabel sama", f"berbeda: {detail}" if detail else "6 tabel sama", ok_ddl)
    else:
        rec.not_tested("Skema", "Kolom dan urutan DDL MySQL kelompok = skema acuan", "berkas DDL tidak disediakan di lingkungan ini")
    # FK di SQLite kelompok
    con = L.connect_readonly()
    fks = []
    for t in ("fact_bike_sales", "fact_market_benchmark"):
        for r in con.execute(f"PRAGMA foreign_key_list({t})").fetchall():
            fks.append((t, r[3], r[2], r[4]))
    rec.add("Skema", "FK di SQLite kelompok = 6 relasi yang ditetapkan", sorted(C.FOREIGN_KEYS), sorted(fks), sorted(C.FOREIGN_KEYS) == sorted(fks))
    rec.add("Skema", "Fakta penjualan TIDAK terhubung ke dim_customer", 0, sum(1 for f in fks if f[0] == "fact_bike_sales" and f[2] == "dim_customer"),
            not any(f[0] == "fact_bike_sales" and f[2] == "dim_customer" for f in fks))

    # ---------------------------------------------------------------- baris, PK, null, duplikat
    for t, n in C.EXPECTED_ROWS.items():
        rec.add("Jumlah baris", f"{t}", n, len(T[t]), len(T[t]) == n)
    for t in C.TABLE_ORDER:
        d = T[t]
        pk = C.PRIMARY_KEYS[t]
        rec.add("PK/Null/Duplikat", f"{t}: PK {pk} unik dan tidak kosong", "unik, 0 null", f"dup={int(d[pk].duplicated().sum())}, null={int(d[pk].isna().sum())}",
                d[pk].is_unique and d[pk].notna().all())
        rec.add("PK/Null/Duplikat", f"{t}: tidak ada nilai kosong", 0, int(d.isna().sum().sum()), d.isna().sum().sum() == 0)
        rec.add("PK/Null/Duplikat", f"{t}: tidak ada baris duplikat penuh", 0, int(d.duplicated().sum()), d.duplicated().sum() == 0)
    for ft, col, dt, dcol in C.FOREIGN_KEYS:
        orphan = int((~T[ft][col].isin(T[dt][dcol])).sum())
        rec.add("FK yatim", f"{ft}.{col} -> {dt}.{dcol}", 0, orphan, orphan == 0)
    for t, cols in (("dim_customer", ["customer_id"]), ("dim_geography", ["region", "country", "state"]),
                    ("dim_date", ["full_date", "date_level"]), ("dim_product", ["product_category", "sub_category", "product"])):
        rec.add("PK/Null/Duplikat", f"{t}: kunci alami {cols} unik", 0, int(T[t].duplicated(cols).sum()), T[t].duplicated(cols).sum() == 0)

    # ---------------------------------------------------------------- angka kontrol
    f = T["fact_bike_sales"]
    for name, val, exp in (("revenue", f.revenue.sum(), C.CONTROL["revenue"]), ("profit", f.profit.sum(), C.CONTROL["profit"]),
                           ("kuantitas", f.order_quantity.sum(), C.CONTROL["quantity"])):
        rec.add("Angka kontrol", f"SUM {name} fact_bike_sales", exp, val, abs(val - exp) < 0.5)
    rec.add("Angka kontrol", "profit = revenue - cost pada semua baris", 0, int(((f.revenue - f.cost - f.profit).abs() > 0.005).sum()),
            ((f.revenue - f.cost - f.profit).abs() <= 0.005).all())
    rec.add("Angka kontrol", "cost = unit_cost x order_quantity pada semua baris", 0, int(((f.cost - f.unit_cost * f.order_quantity).abs() > 0.01).sum()),
            ((f.cost - f.unit_cost * f.order_quantity).abs() <= 0.01).all())
    list_total = f.unit_price * f.order_quantity
    disc = 1 - f.revenue / list_total
    rec.add("Angka kontrol", "revenue <= unit_price x quantity (unit_price = harga daftar; revenue = nilai bersih)", "tidak pernah melebihi",
            f"{int((f.revenue > list_total + 0.01).sum())} baris melebihi; {int((disc > 0.001).sum())} baris di bawah harga daftar (maks {disc.max()*100:.1f}%)",
            (f.revenue <= list_total + 0.01).all(),
            "revenue TIDAK boleh dihitung ulang dari unit_price x quantity; jumlahkan kolom revenue. Rasio dihitung dari total.")
    b = T["fact_market_benchmark"]
    rec.add("Angka kontrol", "Jumlah pembeli survei", C.CONTROL["buyers"], int(b.purchased_bike.sum()), b.purchased_bike.sum() == C.CONTROL["buyers"])
    rec.add("Angka kontrol", "purchased_bike hanya bernilai 0/1", "{0,1}", sorted(b.purchased_bike.unique().tolist()), set(b.purchased_bike.unique()) <= {0, 1})

    # ---------------------------------------------------------------- grain
    sv = L.survey_context(T)
    rec.add("Grain", "Benchmark: 1 baris = 1 responden (customer_key unik)", 1000, int(b.customer_key.nunique()), b.customer_key.nunique() == len(b))
    rec.add("Grain", "Benchmark: pasangan responden x tahun unik", 0, int(sv.duplicated(["customer_key", "year"]).sum()), not sv.duplicated(["customer_key", "year"]).any())
    rec.add("Grain", "Benchmark selalu memakai date_level = Year dan state = All States", "{Year}/{All States}", f"{set(sv.date_level)}/{set(sv.state)}",
            set(sv.date_level) == {"Year"} and set(sv.state) == {"All States"})
    sc = L.sales_context(T)
    rec.add("Grain", "Penjualan selalu memakai date_level = Day", "{Day}", str(set(sc.date_level)), set(sc.date_level) == {"Day"})
    pairs, conflict = L.industry_pairs(T)
    rec.add("Grain", "Pasangan country-year industri = 36", C.CONTROL["country_year_pairs"], len(pairs), len(pairs) == C.CONTROL["country_year_pairs"])
    rec.add("Grain", "Tiap pasangan: tepat 1 nilai pasar & 1 growth, tidak kosong", 0, len(conflict), len(conflict) == 0)
    rec.add("Grain", "Total responden dari 36 pasangan = 1.000", 1000, int(pairs.responden.sum()), pairs.responden.sum() == 1000)
    # join tidak mengalikan baris
    rec.add("Join", "Total revenue sebelum = sesudah join dimensi (penjualan)", float(f.revenue.sum()), float(sc.revenue.sum()),
            abs(f.revenue.sum() - sc.revenue.sum()) < 0.5 and len(sc) == len(f))
    rec.add("Join", "Jumlah baris benchmark sebelum = sesudah join dimensi", len(b), len(sv), len(sv) == len(b))
    rec.add("Join", "Jumlah pembeli sebelum = sesudah join", int(b.purchased_bike.sum()), int(sv.purchased_bike.sum()), b.purchased_bike.sum() == sv.purchased_bike.sum())

    # ---------------------------------------------------------------- SQLite vs CSV
    if source == "sqlite":
        csvT = L.load_from_csv()
        diffs = [t for t in C.TABLE_ORDER if not T[t].reset_index(drop=True).round(4).equals(csvT[t].reset_index(drop=True).round(4)) and
                 not np.allclose(T[t].select_dtypes("number").to_numpy(float), csvT[t].select_dtypes("number").to_numpy(float), equal_nan=True)]
        rec.add("Sumber", "Isi SQLite kelompok = enam CSV export_ETL (kolom numerik)", "0 tabel berbeda", f"{len(diffs)}: {diffs}", not diffs)

    # ---------------------------------------------------------------- skor
    scores, info = K.build_scores(T)
    rec.add("Prediksi", "Skor 1 per responden, kunci customer_key unik & cocok 1:1 dengan benchmark", 1000, int(scores.customer_key.nunique()),
            scores.customer_key.is_unique and set(scores.customer_key) == set(b.customer_key))
    rec.add("Prediksi", "customer_id unik (kunci pencocokan terbukti)", True, info["key_unique"], info["key_unique"])
    rec.add("Prediksi", "Skor berada di [0,1] dan tidak kosong", "0..1", f"{scores.score.min():.3f}..{scores.score.max():.3f}",
            scores.score.between(0, 1).all() and scores.score.notna().all())
    rec.add("Prediksi", "Split latih/uji = 800/200", "800/200", f"{info['n_train']}/{info['n_test']}", (info["n_train"], info["n_test"]) == (800, 200))
    rec.add("Prediksi", "Akurasi uji direproduksi = 03 (65,5%)", 0.655, round(info["test_accuracy_reproduced"], 4), abs(info["test_accuracy_reproduced"] - 0.655) < 0.0006,
            "split ditemukan lewat reproduksi dua metrik; bukan dari file split 03")
    rec.add("Prediksi", "ROC-AUC uji direproduksi = 03 (0,7385)", 0.7385, round(info["test_auc_reproduced"], 4), abs(info["test_auc_reproduced"] - 0.7385) < 0.0006)
    pred_file = C.PRED_DIR / "scores_per_respondent.csv"
    if pred_file.exists():
        pf = pd.read_csv(pred_file)
        rec.add("Prediksi", "File skor terekspor cocok dengan hitung ulang", 0, float((pf.sort_values("customer_key").score.to_numpy() -
                scores.sort_values("customer_key").score.to_numpy()).__abs__().max()), np.allclose(pf.sort_values("customer_key").score, scores.sort_values("customer_key").score))
    else:
        rec.not_tested("Prediksi", "File skor terekspor", "jalankan pipeline dahulu")

    # ---------------------------------------------------------------- SQL = Python
    kp = K.compute_kpis(T, scores).set_index("kpi_id")
    ro = L.connect_readonly()
    q = sql_blocks()

    def one(sql, con=ro):
        return pd.read_sql_query(sql, con)

    r1 = one(q["k1_buyer_rate"]).iloc[0]
    rec.add("SQL = Python", "K1", round(kp.loc["K1", "aktual"], 6), round(r1.aktual_pct, 6), abs(kp.loc["K1", "aktual"] - r1.aktual_pct) < 1e-6)
    kf = K.compute_kpis(T, scores, country="Germany", year=2015).set_index("kpi_id")
    r1f = one(q["k1_buyer_rate_filtered"]).iloc[0]
    rec.add("SQL = Python", "K1 filter Germany 2015", round(kf.loc["K1", "aktual"], 6), round(r1f.aktual_pct, 6), abs(kf.loc["K1", "aktual"] - r1f.aktual_pct) < 1e-6, f"n={int(r1f.responden)}")
    r2 = one(q["k2_age_group_gap"]).iloc[0]
    rec.add("SQL = Python", "K2", round(kp.loc["K2", "aktual"], 6), round(r2.gap_poin, 6), abs(kp.loc["K2", "aktual"] - r2.gap_poin) < 1e-6)
    r3 = one(q["k3_priority_segment"]).iloc[0]
    rec.add("SQL = Python", "K3", round(kp.loc["K3", "aktual"], 6), round(r3.aktual_pct, 6), abs(kp.loc["K3", "aktual"] - r3.aktual_pct) < 1e-6)
    mem = sqlite3.connect(":memory:")
    for t in ("fact_market_benchmark",):
        T[t].to_sql(t, mem, index=False)
    scores[["customer_key", "score", "split"]].to_sql("tmp_scores", mem, index=False)
    r45 = one(q["k4_k5_top20_test"], mem).iloc[0]
    rec.add("SQL = Python", "K4 lift 20% teratas (data uji)", round(kp.loc["K4", "aktual"], 6), round(r45.lift_top20, 6), abs(kp.loc["K4", "aktual"] - r45.lift_top20) < 1e-6)
    rec.add("SQL = Python", "K5 probabilitas rata-rata 20% teratas", round(kp.loc["K5", "aktual"], 6), round(r45.prob_top20_pct, 6), abs(kp.loc["K5", "aktual"] - r45.prob_top20_pct) < 1e-6)
    rec.add("SQL = Python", "K4 identitas capture = 0,2 x lift", round(0.2 * r45.lift_top20, 6), round(r45.capture_top20, 6), abs(0.2 * r45.lift_top20 - r45.capture_top20) < 1e-6,
            "capture dan lift setara -> dihitung sebagai SATU KPI")
    rc = one(q["c1_c2_like_for_like"]).set_index("year")
    rec.add("SQL = Python", "C1 margin Jan-Jul 2016", round(kp.loc["C1", "aktual"], 6), round(rc.loc[2016, "margin_pct"], 6), abs(kp.loc["C1", "aktual"] - rc.loc[2016, "margin_pct"]) < 1e-6)
    yoy = (rc.loc[2016, "revenue"] / rc.loc[2015, "revenue"] - 1) * 100
    rec.add("SQL = Python", "C2 YoY setara bulan 2016 (17.637.789 vs 6.177.742 = +185,51%)", round(kp.loc["C2", "aktual"], 4), round(yoy, 4), abs(kp.loc["C2", "aktual"] - yoy) < 1e-4)
    rec.add("SQL = Python", "Revenue Jan-Jul 2016 dan 2015", "17637789 / 6177742", f"{rc.loc[2016,'revenue']:.0f} / {rc.loc[2015,'revenue']:.0f}",
            rc.loc[2016, "revenue"] == 17637789 and rc.loc[2015, "revenue"] == 6177742)
    full15 = float(sc[(sc.year == 2015)].revenue.sum())
    rec.add("SQL = Python", "Pembanding SALAH (2015 setahun penuh) = 19.945.039 menghasilkan sekitar -11,57%", -11.57, round((rc.loc[2016, "revenue"] / full15 - 1) * 100, 2),
            abs((rc.loc[2016, "revenue"] / full15 - 1) * 100 + 11.57) < 0.01, "ditampilkan sebagai peringatan, tidak dipakai sebagai KPI")
    ct = one(q["control_totals"]).iloc[0]
    rec.add("SQL = Python", "Angka kontrol penjualan via SQL", f"{C.CONTROL['sales_rows']}/{C.CONTROL['revenue']}/{C.CONTROL['profit']}/{C.CONTROL['quantity']}",
            f"{int(ct.baris)}/{int(ct.revenue)}/{int(ct.profit)}/{int(ct.kuantitas)}",
            (int(ct.baris), int(ct.revenue), int(ct.profit), int(ct.kuantitas)) == (C.CONTROL['sales_rows'], C.CONTROL['revenue'], C.CONTROL['profit'], C.CONTROL['quantity']))
    ip = one(q["industry_pairs"])
    rec.add("SQL = Python", "36 pasangan industri via SQL, semua nilai_unik = growth_unik = 1", "36 dan 0 konflik", f"{len(ip)} dan {int(((ip.nilai_unik != 1) | (ip.growth_unik != 1)).sum())} konflik",
            len(ip) == 36 and ((ip.nilai_unik == 1) & (ip.growth_unik == 1)).all())
    orph = one(q["integrity_orphans"])
    rec.add("SQL = Python", "Query FK yatim: semua 0", 0, int(orph.yatim.sum()), orph.yatim.sum() == 0)
    one(q["industry_total_by_year"]); one(q["sales_vs_industry_same_grain"])
    rec.add("SQL = Python", "Query industri dan perbandingan dua fakta (agregasi terpisah) berjalan", "tanpa error", "tanpa error", True)
    ro.close()

    # ---------------------------------------------------------------- MySQL/MariaDB (diuji hanya bila server tersedia)
    import mysql_db as M
    if not M.available():
        rec.not_tested("MySQL", "Star schema di MySQL/MariaDB = CSV/SQLite; SQL = Python", "server MySQL/MariaDB tidak tersedia atau belum dimuat (lihat notebook Colab bagian MySQL)")
    else:
        try:
            cnt = M.row_counts()
            rec.add("MySQL", "Jumlah baris 6 tabel di MySQL", str(C.EXPECTED_ROWS), str(cnt), cnt == C.EXPECTED_ROWS)
            MT = M.load_from_mysql()
            for t in C.TABLE_ORDER:
                a = MT[t][C.SCHEMA[t]].reset_index(drop=True); b = T[t][C.SCHEMA[t]].reset_index(drop=True)
                try:
                    pd.testing.assert_frame_equal(a, b, check_dtype=False, check_exact=False, atol=1e-6)
                    same = True
                except AssertionError:
                    same = False
                rec.add("MySQL", f"Isi tabel {t} di MySQL = sumber kelompok (semua sel)", "identik", "identik" if same else "berbeda", same)
            ct2 = M.query(q["control_totals"]).iloc[0]
            got = (int(ct2.baris), int(ct2.revenue), int(ct2.profit), int(ct2.kuantitas))
            exp = (C.CONTROL["sales_rows"], C.CONTROL["revenue"], C.CONTROL["profit"], C.CONTROL["quantity"])
            rec.add("MySQL", "Angka kontrol penjualan di MySQL", str(exp), str(got), got == exp)
            orph2 = M.query(q["integrity_orphans"])
            rec.add("MySQL", "FK yatim di MySQL: semua 0", 0, int(orph2.yatim.sum()), orph2.yatim.sum() == 0)
            for nm, key, col in (("K1", "k1_buyer_rate", "aktual_pct"), ("K2", "k2_age_group_gap", "gap_poin"), ("K3", "k3_priority_segment", "aktual_pct")):
                v = float(M.query(q[key]).iloc[0][col])
                rec.add("MySQL", f"{nm}: SQL di MySQL = Python", round(kp.loc[nm, "aktual"], 6), round(v, 6), abs(kp.loc[nm, "aktual"] - v) < 5e-3,
                        "toleransi 0,005: DECIMAL MySQL membulatkan pembagian (division_precision_increment=4)")
        except Exception as e:  # noqa: BLE001
            rec.add("MySQL", "Pengujian MySQL berjalan tanpa error", "tanpa error", f"{type(e).__name__}: {e}"[:200], False)

    # ---------------------------------------------------------------- filter
    all_n = kp.loc["K1", "n"]
    by_c = [K.compute_kpis(T, scores, country=c).set_index("kpi_id").loc["K1", "n"] for c in sorted(T["dim_geography"].country.unique())]
    rec.add("Filter", "Jumlah responden semua negara = 1.000", 1000, int(sum(by_c)), sum(by_c) == all_n == 1000)
    by_y = [K.compute_kpis(T, scores, year=y).set_index("kpi_id").loc["K1", "n"] for y in sorted(scores.year.unique())]
    rec.add("Filter", "Jumlah responden semua tahun = 1.000", 1000, int(sum(by_y)), sum(by_y) == 1000)
    z = K.compute_kpis(T, scores, country="Canada", year=2011).set_index("kpi_id")
    rec.add("Filter", "Sampel terlalu kecil (Canada 2011, n=2) -> Data Tidak Tersedia", K.TIDAK_TERSEDIA, z.loc["K1", "status"], z.loc["K1", "status"] == K.TIDAK_TERSEDIA)
    z2 = K.compute_kpis(T, scores, year=2011).set_index("kpi_id")
    rec.add("Filter", "Tahun 2011 tanpa pembanding -> C2 Data Tidak Tersedia", K.TIDAK_TERSEDIA, z2.loc["C2", "status"], z2.loc["C2", "status"] == K.TIDAK_TERSEDIA)
    z3 = K.compute_kpis(T, scores, country="Germany").set_index("kpi_id")
    rec.add("Filter", "Filter negara Germany bekerja pada survei dan penjualan", "n survei < 1000; n penjualan < 112034", f"{int(z3.loc['K1','n'])}; {int(z3.loc['C1','n'])}",
            z3.loc["K1", "n"] < 1000 and z3.loc["C1", "n"] < 112034)
    z4 = K.compute_kpis(T, scores, segment={"age_group": ["Adults (35-64)"]}).set_index("kpi_id")
    rec.add("Filter", "Filter segmen mengubah KPI survei tapi tidak penjualan", "C1 tetap", f"C1 {z4.loc['C1','aktual']:.4f} vs {kp.loc['C1','aktual']:.4f}",
            z4.loc["K1", "n"] < 1000 and abs(z4.loc["C1", "aktual"] - kp.loc["C1", "aktual"]) < 1e-9)
    # status tidak bergantung pada pilihan tampilan
    ok_status = all(s in ("Tercapai", "Tidak Tercapai", K.TIDAK_TERSEDIA) for s in kp.status)
    rec.add("Filter", "Semua KPI punya status Tercapai/Tidak Tercapai/Data Tidak Tersedia", "ya", "ya" if ok_status else "tidak", ok_status)
    rec.add("KPI", "Minimal 5 KPI bisnis berbeda dapat dihitung", ">= 5", int((kp.jenis.str.startswith("KPI bisnis") & (kp.status != K.TIDAK_TERSEDIA)).sum()),
            (kp.jenis.str.startswith("KPI bisnis") & (kp.status != K.TIDAK_TERSEDIA)).sum() >= 5)

    # ---------------------------------------------------------------- angka yang dikutip di rekomendasi
    cars = sv.assign(cb=sv.cars.clip(upper=2))
    lo = cars[cars.cars <= 1]; hi = cars[cars.cars >= 2]
    rec.add("Rekomendasi", "R1: 0-1 mobil 58,9% (n=514) vs 2+ mobil 36,6% (n=486), selisih 22,3 poin", "58.9/514; 36.6/486",
            f"{lo.purchased_bike.mean()*100:.1f}/{len(lo)}; {hi.purchased_bike.mean()*100:.1f}/{len(hi)}",
            round(lo.purchased_bike.mean() * 100, 1) == 58.9 and round((lo.purchased_bike.mean() - hi.purchased_bike.mean()) * 100, 1) == 22.3 and len(lo) == 514 and round(hi.purchased_bike.mean() * 100, 1) == 36.6 and len(hi) == 486)
    sen = sv[sv.age_group == "Seniors (64+)"]; far = sv[sv.commute_distance == "More than 10 Miles"]
    rec.add("Rekomendasi", "R4: Seniors 28,8% (n=59); komuter >10 mil 29,7% (n=111)", "28.8/59; 29.7/111",
            f"{sen.purchased_bike.mean()*100:.1f}/{len(sen)}; {far.purchased_bike.mean()*100:.1f}/{len(far)}",
            round(sen.purchased_bike.mean() * 100, 1) == 28.8 and len(sen) == 59 and round(far.purchased_bike.mean() * 100, 1) == 29.7 and len(far) == 111)
    bands = sv.assign(b=pd.cut(sv.income, [0, 30, 60, 90, 1e9], right=False)).groupby("b", observed=True).purchased_bike.mean().mul(100).round(1).tolist()
    rec.add("Rekomendasi", "R3: pita income 40,1 / 49,8 / 47,9 / 52,8", [40.1, 49.8, 47.9, 52.8], bands, bands == [40.1, 49.8, 47.9, 52.8])
    cat = pd.read_csv(C.MAIN_OUT_DIR / "kpi" / "sales_like_for_like_by_category.csv") if (C.MAIN_OUT_DIR / "kpi" / "sales_like_for_like_by_category.csv").exists() else None
    if cat is not None:
        bk = cat[(cat.tahun == 2016) & (cat.product_category == "Bikes")].yoy_setara_pct.iloc[0]
        rec.add("Rekomendasi", "R5: YoY setara Bikes 2016 = +92,6%", 92.6, round(bk, 1), round(bk, 1) == 92.6)
    # ---------------------------------------------------------------- dashboard Streamlit (AppTest)
    try:
        from streamlit.testing.v1 import AppTest
        at = AppTest.from_file(str(C.WORK_DIR / "dashboard" / "app.py"), default_timeout=300).run()
        ex = [e.value for e in at.exception]
        sel = {s.label: s for s in at.selectbox}
        sel["Negara"].select("Germany").run()
        ex += [e.value for e in at.exception]
        rec.add("Streamlit", "app.py berjalan (AppTest), 5 bagian halaman, filter negara tanpa exception", "0 exception; 5 bagian", f"{len(ex)} exception; {len(at.header)} bagian", not ex and len(at.header) == 5,
                "streamlit.testing.v1.AppTest; bukan uji tampilan di browser")
    except Exception as e:  # noqa: BLE001
        rec.not_tested("Streamlit", "app.py berjalan", f"AppTest gagal dijalankan: {type(e).__name__}: {e}")

    return rec.df()


def save(df: pd.DataFrame, name="validation_results"):
    C.ensure_write_dirs()
    df.to_csv(C.VAL_DIR / f"{name}.csv", index=False, encoding="utf-8-sig")
    summ = df.status.value_counts().to_dict()
    (C.VAL_DIR / f"{name}_summary.json").write_text(json.dumps(summ, indent=2), encoding="utf-8")
    return summ


if __name__ == "__main__":
    d = run()
    check = Recorder(); check.rows = d.to_dict("records")
    check_source_integrity(check)
    d = check.df()
    print(save(d))
    print(d[d.status != PASS][["id", "kelompok", "uji", "status", "actual"]].to_string())
