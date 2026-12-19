"""Akses MySQL/MariaDB untuk warehouse kelompok.

Dua peran:
  1. setup_from_csv(): MEMBUAT database dari DDL kelompok + enam CSV export_ETL. Hanya untuk server uji/Colab
     (DDL kelompok berisi DROP TABLE). Menolak berjalan bila database sudah berisi data kecuali force=True.
  2. load_from_mysql(): MEMBACA enam tabel (SELECT saja, sesi read-only) untuk KPI, validasi, dan dashboard.

Koneksi dari variabel lingkungan (tanpa kata sandi tertanam di kode):
  DWBI_MYSQL_HOST (127.0.0.1)  DWBI_MYSQL_PORT (3306)  DWBI_MYSQL_USER (dwbi_ro)
  DWBI_MYSQL_PASSWORD ()       DWBI_MYSQL_DB (dw_bike_retail)
"""
from __future__ import annotations

import datetime as dt
import os

import pandas as pd

import config as C


def settings() -> dict:
    return dict(host=os.environ.get("DWBI_MYSQL_HOST", "127.0.0.1"), port=int(os.environ.get("DWBI_MYSQL_PORT", "3306")),
                user=os.environ.get("DWBI_MYSQL_USER", "dwbi_ro"), password=os.environ.get("DWBI_MYSQL_PASSWORD", ""),
                database=os.environ.get("DWBI_MYSQL_DB", "dw_bike_retail"))


def connect(read_only: bool = True, **override):
    import pymysql
    s = {**settings(), **override}
    con = pymysql.connect(charset="utf8mb4", connect_timeout=5, **s)
    if read_only:
        with con.cursor() as cur:
            cur.execute("SET SESSION TRANSACTION READ ONLY")
    return con


def available() -> bool:
    try:
        con = connect()
        with con.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM fact_bike_sales")
            ok = cur.fetchone()[0] > 0
        con.close()
        return ok
    except Exception:  # noqa: BLE001
        return False


def _fix(df: pd.DataFrame) -> pd.DataFrame:
    for c in df.columns:
        if df[c].dtype == object:
            first = df[c].dropna().head(1)
            if len(first) and isinstance(first.iloc[0], (dt.date, dt.datetime)):
                df[c] = df[c].astype(str).str[:10]
    return df


def load_from_mysql() -> dict[str, pd.DataFrame]:
    con = connect(read_only=True)
    try:
        return {t: _fix(pd.read_sql(f"SELECT * FROM `{t}` ORDER BY `{C.PRIMARY_KEYS[t]}`", con, coerce_float=True)) for t in C.TABLE_ORDER}
    finally:
        con.close()


def row_counts() -> dict[str, int]:
    con = connect()
    try:
        out = {}
        with con.cursor() as cur:
            for t in C.TABLE_ORDER:
                cur.execute(f"SELECT COUNT(*) FROM `{t}`")
                out[t] = int(cur.fetchone()[0])
        return out
    finally:
        con.close()


def query(sql: str) -> pd.DataFrame:
    con = connect()
    try:
        return pd.read_sql(sql, con, coerce_float=True)
    finally:
        con.close()


def setup_from_csv(root_user: str = "root", root_password: str = "", unix_socket: str | None = None,
                   ro_user: str = "dwbi_ro", ro_password: str = "dwbi", force: bool = False, chunk: int = 5000) -> dict[str, int]:
    """Buat database dari DDL kelompok lalu muat CSV (urutan: 4 dimensi, lalu 2 fakta). Buat pengguna SELECT-saja."""
    import pymysql
    if C.DDL_MYSQL is None or not C.DDL_MYSQL.exists():
        raise FileNotFoundError("dw_bike_retail_ddl_mysql.sql tidak ditemukan")
    kw = dict(user=root_user, password=root_password, charset="utf8mb4", autocommit=False)
    kw.update(dict(unix_socket=unix_socket) if unix_socket else dict(host=settings()["host"], port=settings()["port"]))
    con = pymysql.connect(**kw)
    try:
        with con.cursor() as cur:
            cur.execute("SHOW DATABASES LIKE 'dw_bike_retail'")
            if cur.fetchone():
                cur.execute("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='dw_bike_retail' AND table_rows>0")
                if cur.fetchone()[0] and not force:
                    raise RuntimeError("Database dw_bike_retail sudah berisi data; DDL kelompok memakai DROP TABLE. Gunakan server kosong atau force=True.")
        ddl = C.DDL_MYSQL.read_text(encoding="utf-8")
        with con.cursor() as cur:
            for stmt in [s.strip() for s in ddl.split(";") if s.strip() and not all(l.strip().startswith("--") or not l.strip() for l in s.splitlines())]:
                cur.execute(stmt)
        con.commit()
        with con.cursor() as cur:
            cur.execute("USE `dw_bike_retail`")
            cur.execute("SET FOREIGN_KEY_CHECKS=1")
            for t in C.TABLE_ORDER:
                df = pd.read_csv(C.EXPORT_DIR / f"{t}.csv", encoding="utf-8-sig")
                cols = ", ".join(f"`{c}`" for c in df.columns)
                ph = ", ".join(["%s"] * len(df.columns))
                rows = df.astype(object).where(df.notna(), None).values.tolist()
                for i in range(0, len(rows), chunk):
                    cur.executemany(f"INSERT INTO `{t}` ({cols}) VALUES ({ph})", rows[i:i + chunk])
                con.commit()
            cur.execute(f"CREATE USER IF NOT EXISTS '{ro_user}'@'%' IDENTIFIED BY '{ro_password}'")
            cur.execute(f"CREATE USER IF NOT EXISTS '{ro_user}'@'localhost' IDENTIFIED BY '{ro_password}'")
            cur.execute(f"GRANT SELECT ON `dw_bike_retail`.* TO '{ro_user}'@'%'")
            cur.execute(f"GRANT SELECT ON `dw_bike_retail`.* TO '{ro_user}'@'localhost'")
            cur.execute("FLUSH PRIVILEGES")
        con.commit()
    finally:
        con.close()
    os.environ.setdefault("DWBI_MYSQL_USER", ro_user)
    os.environ.setdefault("DWBI_MYSQL_PASSWORD", ro_password)
    return row_counts()

