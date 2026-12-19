# Deploy dashboard ke Streamlit Community Cloud

Folder ini sudah siap diunggah. Isinya dashboard, 6 CSV star schema, model 03, dan skor yang sudah dihitung.
Sudah diuji lokal: dashboard jalan tanpa error dan angka KPI sama dengan di Colab (K1 48%, K2 23 poin, K3 49%, K4 1,8x, K5 71%).

## 1. Taruh di GitHub
1. Buat akun di github.com (kalau belum punya), lalu klik **New repository**.
2. Nama bebas, misalnya `dashboard-kpi-sepeda`. Pilih **Private** (data penjualan 112 ribu baris ada di CSV).
3. Klik **uploading an existing file**, lalu seret SEMUA isi folder `deploy_streamlit`
   (streamlit_app.py, requirements.txt, folder dashboard, scripts, data, output).
   Pastikan folder ikut terunggah, bukan hanya file di luar.
4. Klik **Commit changes**.

## 2. Deploy
1. Buka share.streamlit.io, login dengan GitHub, izinkan akses ke repositori tadi.
2. Klik **Create app**, pilih repositori itu, branch `main`.
3. **Main file path:** `streamlit_app.py`
4. Klik **Deploy**. Tunggu 2 sampai 5 menit.
5. Link `https://....streamlit.app` muncul. Kirim link itu ke dosen.

## Catatan
- Tidak perlu MySQL atau ngrok. Data dibaca dari CSV.
- Kalau muncul error versi paket, ganti Python ke 3.12 di Advanced settings saat deploy.
- Aplikasi bisa "tidur" kalau lama tidak dibuka. Klik tombol bangunkan, atau buka sendiri sebelum presentasi.
