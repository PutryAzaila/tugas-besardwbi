"""Inferensi model 03 (Logistic Regression) TANPA melatih ulang dan TANPA memuat joblib secara bebas.

Alasan: joblib adalah pickle; memuatnya bisa mengeksekusi kode. File kelompok dibuat dengan
scikit-learn 1.6.1 dan lingkungan ini memakai versi lain. Karena itu:
  1. File dibaca dengan unpickler ALLOWLIST: kelas sklearn.* diganti objek penampung data biasa
     (tidak ada kode sklearn yang dijalankan), hanya numpy/joblib-array yang diizinkan.
  2. Parameter terlatih (scaler, kategori one-hot, koefisien) diambil sebagai array.
  3. Probabilitas dihitung manual: p = sigmoid(intercept + x . coef). Hasil identik dengan predict_proba.

Skor ditulis ke output/predictions/ saja. Tidak ada penulisan ke enam tabel warehouse.
"""
from __future__ import annotations

import hashlib
import pickle
from dataclasses import dataclass

import numpy as np
import pandas as pd

import config as C

NUMERIC = ["age", "income", "children", "cars", "year", "industry_market_value_usd", "industry_yoy_growth_pct"]
CATEGORICAL = ["gender", "marital_status", "education", "occupation", "home_owner", "commute_distance",
               "region", "country"]
MODEL_VERSION = "03 Logistic Regression (best_model_bike_retail.joblib, sklearn 1.6.1)"


class _Stub:
    """Penampung objek sklearn: hanya menyimpan state, tidak menjalankan logika."""
    def __init__(self, *a, **k):
        self.state: dict = {}

    def __setstate__(self, state):
        self.state = state if isinstance(state, dict) else {"_raw": state}


def _stub_class(module: str, name: str):
    return type(name, (_Stub,), {"_origin": f"{module}.{name}"})


_ALLOWED_PREFIX = ("numpy", "joblib.numpy_pickle")
_ALLOWED_BUILTINS = {"object", "set", "frozenset", "slice", "tuple", "list", "dict", "bytearray", "complex"}
_ALLOWED_OTHER = {("collections", "OrderedDict"), ("copyreg", "_reconstructor"), ("copyreg", "__newobj__"),
                  ("_codecs", "encode")}


def _safe_load(path):
    from joblib.numpy_pickle import NumpyUnpickler

    class SafeUnpickler(NumpyUnpickler):
        def find_class(self, module, name):
            if module.startswith("sklearn."):
                return _stub_class(module, name)
            if module.startswith(_ALLOWED_PREFIX):
                return super().find_class(module, name)
            if module == "builtins" and name in _ALLOWED_BUILTINS:
                return super().find_class(module, name)
            if (module, name) in _ALLOWED_OTHER:
                return super().find_class(module, name)
            raise pickle.UnpicklingError(f"Kelas ditolak oleh allowlist: {module}.{name}")

    with open(path, "rb") as fh:
        return SafeUnpickler(str(path), fh, True, None).load()


@dataclass
class ModelParams:
    num_cols: list
    cat_cols: list
    mean: np.ndarray
    scale: np.ndarray
    categories: list
    coef: np.ndarray
    intercept: float
    classes: list
    sklearn_version: str
    sha256: str


def extract_params(path=None) -> ModelParams:
    path = path or C.JOBLIB_PATH
    sha = hashlib.sha256(open(path, "rb").read()).hexdigest()
    pipe = _safe_load(path)
    steps = dict(pipe.state["steps"])
    pre, clf = steps["pre"], steps[[k for k in steps if k != "pre"][0]]
    tr = {name: (obj, cols) for name, obj, cols in pre.state["transformers_"] if name in ("num", "cat")}
    scaler, num_cols = tr["num"]
    ohe, cat_cols = tr["cat"]
    return ModelParams(
        num_cols=list(num_cols), cat_cols=list(cat_cols),
        mean=np.asarray(scaler.state["mean_"], float), scale=np.asarray(scaler.state["scale_"], float),
        categories=[list(c) for c in ohe.state["categories_"]],
        coef=np.asarray(clf.state["coef_"], float).ravel(), intercept=float(np.asarray(clf.state["intercept_"]).ravel()[0]),
        classes=list(clf.state["classes_"]), sklearn_version=str(pre.state.get("_sklearn_version", "?")), sha256=sha)


def to_model_frame(survey: pd.DataFrame) -> pd.DataFrame:
    """Bangun fitur seperti 03 dari join fakta benchmark + dimensi (kolom `year` = tahun survei)."""
    return survey[NUMERIC + CATEGORICAL].copy()


def predict_proba(frame: pd.DataFrame, p: ModelParams) -> np.ndarray:
    """Probabilitas membeli (kelas positif = 1 / 'Yes')."""
    x_num = (frame[p.num_cols].to_numpy(float) - p.mean) / p.scale
    blocks = [x_num]
    for col, cats in zip(p.cat_cols, p.categories):
        v = frame[col].to_numpy()
        blocks.append(np.stack([(v == c) for c in cats], axis=1).astype(float))   # handle_unknown='ignore' -> nol semua
    x = np.hstack(blocks)
    z = p.intercept + x @ p.coef
    return 1.0 / (1.0 + np.exp(-z))
