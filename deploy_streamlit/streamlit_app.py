"""Pintu masuk untuk Streamlit Community Cloud.

Menunjuk data ke folder data/ di repositori ini, lalu menjalankan dashboard/app.py.
Cara deploy: pilih file ini (streamlit_app.py) sebagai Main file path.
"""
import os
import runpy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.environ.setdefault("DWBI_KELOMPOK_DIR", str(ROOT / "data"))
sys.path.insert(0, str(ROOT / "dashboard"))
runpy.run_path(str(ROOT / "dashboard" / "app.py"), run_name="__main__")
