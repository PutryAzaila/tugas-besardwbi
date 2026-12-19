"""Dashboard KPI pelanggan (Streamlit), Kelompok 1.

Gaya dashboard BI (seperti Power BI atau Tableau): header penuh, menu halaman di kiri, kartu KPI satu baris,
visual berupa kotak dengan judul kecil, palet Tableau. Satu halaman yang di-scroll; menu kiri meloncat ke tiap bagian.

Jalankan dari folder DWBI_Lanjutan:   python -m streamlit run dashboard/app.py
Data dibaca dari star schema kelompok (MySQL bila ada, kalau tidak SQLite atau CSV) dan skor model 03.
Tidak ada pelatihan ulang. Di Colab dashboard dibuka lewat ngrok.
"""
from __future__ import annotations

import html
import math

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import kpi as D

st.set_page_config(page_title="Dashboard KPI Pelanggan", layout="wide", initial_sidebar_state="expanded")

NAVY, CANVAS, INK, MUTED, LINE = "#1F2F4D", "#EEF0F3", "#252423", "#605E5C", "#E1DFDD"
BIRU, ORANYE, MERAH, HIJAU, TOSCA = "#4E79A7", "#F28E2B", "#E15759", "#59A14F", "#76B7B2"

st.markdown(f"""<style>
@import url('https://fonts.googleapis.com/css2?family=Open+Sans:wght@400;600;700&display=swap');
#MainMenu, footer, header, [data-testid="stHeader"], [data-testid="stToolbar"], [data-testid="stDecoration"] {{display:none!important}}
html, body, [class*="css"], .stApp {{font-family:"Open Sans","Segoe UI",system-ui,sans-serif!important;color:{INK}}}
.stApp{{background:{CANVAS}}}
.block-container, [data-testid="stMainBlockContainer"]{{max-width:100%!important;padding:0 1.6rem 3rem 1.6rem!important}}
[data-testid="stSidebar"]{{background:#fff;border-right:1px solid {LINE};min-width:230px!important;max-width:230px!important}}
[data-testid="stSidebar"] .block-container{{padding:1rem .9rem!important}}
.side-grup{{font-size:.7rem;font-weight:700;color:{MUTED};text-transform:uppercase;letter-spacing:.07em;margin:1.1rem 0 .25rem 0}}
.side a{{display:block;color:{INK};text-decoration:none;font-size:.9rem;padding:.38rem .6rem;border-left:3px solid transparent}}
.side a:hover{{background:#F3F2F1;border-left-color:{BIRU}}}
.hdr{{background:{NAVY};color:#fff;padding:.9rem 1.6rem;margin:0 -1.6rem 1rem -1.6rem;display:flex;justify-content:space-between;align-items:center}}
.hdr b{{font-size:1.25rem;font-weight:700}}
.hdr span{{font-size:.85rem;opacity:.8}}
h2{{background:{NAVY};color:#fff!important;font-size:1rem!important;font-weight:600!important;padding:.55rem 1rem!important;margin:1.8rem 0 .8rem 0!important;letter-spacing:.01em}}
[class*="st-key-v_"]{{background:#fff;border:1px solid {LINE};border-radius:2px;padding:.8rem 1rem}}
.vt{{font-size:.84rem;font-weight:700;color:{INK};padding-bottom:.35rem;margin-bottom:.5rem;border-bottom:1px solid #EDEBE9}}
.cat{{font-size:.76rem;color:{MUTED};line-height:1.4;margin-top:.3rem}}
.kartu{{background:#fff;border:1px solid {LINE};border-left:5px solid var(--c);padding:.7rem 1rem .8rem 1rem;min-height:128px;box-sizing:border-box}}
.kartu .l{{font-size:.76rem;color:{MUTED};font-weight:600;min-height:2.1em;line-height:1.25}}
.kartu .v{{font-size:2.15rem;font-weight:700;line-height:1.1;color:{INK}}}
.kartu .t{{font-size:.76rem;color:{MUTED};margin-top:.2rem}}
.kartu .s{{font-size:.76rem;font-weight:700;color:var(--c);margin-top:.1rem}}
.kartu .trek{{height:5px;background:#EDEBE9;position:relative;margin-top:.55rem}}
.kartu .isi{{position:absolute;left:0;top:0;bottom:0;background:var(--c)}}
.kartu .gar{{position:absolute;top:-4px;bottom:-4px;width:2px;background:{INK}}}
table.saran{{width:100%;border-collapse:collapse;font-size:.86rem}}
table.saran th{{text-align:left;background:#F3F2F1;color:{MUTED};font-size:.74rem;text-transform:uppercase;letter-spacing:.05em;padding:.5rem .6rem}}
table.saran td{{padding:.65rem .6rem;border-bottom:1px solid {LINE};vertical-align:top;line-height:1.4}}
table.saran td.n{{font-weight:700;color:{BIRU};width:2rem}}
table.saran td.a{{font-weight:600;width:34%}}
</style>""", unsafe_allow_html=True)

DIM = {"age_group": "Kelompok umur", "gender": "Gender", "income_band": "Kelompok income", "marital_status": "Status pernikahan",
       "home_owner": "Punya rumah", "education": "Pendidikan", "occupation": "Pekerjaan", "cars_band": "Jumlah mobil",
       "children_band": "Jumlah anak", "commute_distance": "Jarak komuter", "region": "Wilayah", "country": "Negara"}
NAMA = {"K1": "Proporsi pembeli", "K2": "Kesenjangan antar kelompok umur", "K3": "Pembelian di segmen prioritas",
        "K4": "Ketepatan sasaran promosi (lift)", "K5": "Perkiraan pembelian prospek teratas"}
ARTI = {"K1": "Dari 100 responden survei, berapa yang membeli sepeda.",
        "K2": "Selisih tingkat pembelian kelompok umur tertinggi dan terendah. Makin kecil makin merata.",
        "K3": "Dari 100 orang berpenghasilan tinggi (income 60 ke atas), berapa yang membeli.",
        "K4": "Berapa kali lebih banyak pembeli didapat bila menghubungi 20% skor tertinggi dibanding memilih acak. 1x = sama saja. Dihitung dari skor model prediksi.",
        "K5": "Dari 100 prospek dengan skor tertinggi, perkiraan yang akan membeli. Dihitung dari skor model prediksi."}


@st.cache_data(show_spinner="Membaca data...")
def get_ctx(source: str):
    return D.load_context(source)


@st.cache_resource(show_spinner=False)
def get_model():
    return D.model_params()


def ok(v):
    return v is not None and not (isinstance(v, float) and math.isnan(v))


def tata(fig, tinggi=290):
    fig.update_layout(template="simple_white", height=tinggi, margin=dict(l=4, r=4, t=6, b=4), font=dict(family="Open Sans, Segoe UI, sans-serif", color=INK, size=12),
                      plot_bgcolor="white", paper_bgcolor="white", legend_title_text="", showlegend=False)
    fig.update_xaxes(showgrid=False, title="")
    fig.update_yaxes(gridcolor="#EDEBE9", title="")
    return fig


def sorot(n, idx):
    return [ORANYE if i == idx else BIRU for i in range(n)]


def judul(teks, ket=None):
    st.markdown(f'<div class="vt">{teks}</div>' + (f'<div class="cat" style="margin:-.3rem 0 .4rem 0">{ket}</div>' if ket else ""), unsafe_allow_html=True)


def kartu(label, nilai, target=None, status=None, tip="", skala=None, aktual=None, tgt_num=None):
    warna = {"Tercapai": HIJAU, "Tidak Tercapai": MERAH}.get(status, BIRU)
    ket = {"Tercapai": "Tercapai", "Tidak Tercapai": "Belum tercapai"}.get(status, "")
    bar = ""
    if skala and aktual is not None and tgt_num is not None:
        bar = f'<div class="trek"><div class="isi" style="width:{min(aktual/skala*100, 100):.1f}%"></div><div class="gar" style="left:{min(tgt_num/skala*100, 100):.1f}%"></div></div>'
    return (f'<div class="kartu" style="--c:{warna}" title="{html.escape(tip)}"><div class="l">{label}</div><div class="v">{nilai}</div>'
            f'{"<div class=t>" + target + "</div>" if target else ""}{"<div class=s>" + ket + "</div>" if ket else ""}{bar}</div>')


try:
    tables, scores, info, used = get_ctx("mysql")
except Exception as e:  # noqa: BLE001
    st.error(f"Data tidak bisa dibaca: {e}")
    st.stop()

# ------------------------------------------------------------------ header dan menu kiri
st.markdown('<div class="hdr"><b>Dashboard KPI Pelanggan</b><span>Penjualan sepeda di Eropa · Kelompok 1 · PS1SI-08-REG1</span></div>', unsafe_allow_html=True)
st.sidebar.markdown(
    '<div class="side"><div class="side-grup">KPI</div><a href="#kpi">1  Target KPI</a>'
    '<div class="side-grup">Analisis data</div><a href="#penjualan">2  Penjualan</a><a href="#pelanggan">3  Pelanggan</a>'
    '<div class="side-grup">Prediksi (model)</div><a href="#prediksi">4  Peluang membeli</a>'
    '<div class="side-grup">Rekomendasi</div><a href="#saran">5  Saran</a></div>', unsafe_allow_html=True)
st.sidebar.caption("Arahkan kursor ke kartu atau judul untuk melihat arti angkanya.")

# ------------------------------------------------------------------ filter
with st.container(key="v_filter"):
    f1, f2, f3, f4 = st.columns(4)
    country = f1.selectbox("Negara", ["Semua"] + sorted(tables["dim_geography"].country.unique()), help="Memengaruhi angka survei dan penjualan")
    year = f2.selectbox("Tahun", ["Semua"] + [int(y) for y in sorted(scores.year.unique())], help="Memengaruhi angka survei dan penjualan")
    age_sel = f3.multiselect("Kelompok umur", sorted(scores.age_group.unique()), placeholder="Semua", help="Hanya memengaruhi angka survei (KPI, pelanggan, prediksi)")
    cat_sel = f4.multiselect("Kategori produk", sorted(tables["dim_product"].product_category.unique()), placeholder="Semua", help="Hanya memengaruhi angka penjualan")
ctry = None if country == "Semua" else country
yr = None if year == "Semua" else int(year)
seg = {"age_group": age_sel} if age_sel else None
kp = D.kpi_table(tables, scores, ctry, yr, seg)
K = kp.set_index("kpi_id")

# ================================================================== 1. KPI
st.header("1  KPI: apakah target tercapai?", anchor="kpi")
if K.loc["K1", "n"] == 0:
    st.warning("Tidak ada data untuk pilihan filter ini. Longgarkan filter.")
inti = ["K1", "K2", "K3", "K4", "K5"]
kols = st.columns(5)
for kol, i in zip(kols, inti):
    r = K.loc[i]
    ada = ok(r.aktual)
    if r.satuan == "kali (x)":
        nilai, tgt, puncak = (f"{r.aktual:.1f}x" if ada else "-"), f"Target ≥ {r.target:.2f}x", max(r.aktual if ada else 0, r.target) * 1.3
    elif "poin" in r.satuan:
        nilai, tgt, puncak = (f"{r.aktual:.0f} poin" if ada else "-"), f"Target ≤ {r.target:.0f} poin", max(r.aktual if ada else 0, r.target) * 1.3
    else:
        nilai, tgt, puncak = (f"{r.aktual:.0f}%" if ada else "-"), f"Target ≥ {r.target:.0f}%", max(r.aktual if ada else 0, r.target) * 1.3
    kol.markdown(kartu(f"{i} · {NAMA[i]}", nilai, tgt, r.status, ARTI[i], puncak, r.aktual if ada else 0, r.target), unsafe_allow_html=True)
st.caption("Garis hitam pada batang = target. K4 dan K5 dihitung dari skor model prediksi (bagian 4). Target masih usulan dan belum disepakati kelompok.")

# ================================================================== 2. Penjualan
st.header("2  Analisis penjualan", anchor="penjualan")
s = D.filter_sales(tables, ctry, yr, cat_sel or None)
if s.empty:
    st.warning("Tidak ada data penjualan untuk pilihan filter ini.")
else:
    rev, prof = s.revenue.sum(), s.profit.sum()
    c = st.columns(4)
    c[0].markdown(kartu("Total pendapatan", f"{rev:,.0f}", tip="Nilai seluruh penjualan (revenue)"), unsafe_allow_html=True)
    c[1].markdown(kartu("Total laba", f"{prof:,.0f}", tip="Pendapatan dikurangi biaya (profit)"), unsafe_allow_html=True)
    c[2].markdown(kartu("Margin laba", f"{prof/rev*100:.0f}%", tip="Laba dibagi pendapatan: dari tiap 100 pendapatan, berapa jadi laba"), unsafe_allow_html=True)
    c[3].markdown(kartu("Pertumbuhan Jan–Jul 2016", "+185,5%", "dibanding Jan–Jul 2015", tip="Dibandingkan pada bulan yang sama. Dibanding 2015 setahun penuh hasilnya menyesatkan (−11,57%)."), unsafe_allow_html=True)
    y = s.groupby("year").agg(revenue=("revenue", "sum"), bulan=("month", "max")).reset_index()
    y["label"] = y.apply(lambda r: f"{int(r.year)}" + ("*" if r.bulan != 12 else ""), axis=1)
    pc = s.groupby("product_category").agg(revenue=("revenue", "sum"), profit=("profit", "sum")).reset_index().sort_values("revenue")
    pc["margin_pct"] = pc.profit / pc.revenue * 100
    iy = int(y.revenue.values.argmax())
    st.write("")
    g1, g2 = st.columns(2)
    with g1.container(key="v_g1"):
        judul("Pendapatan per tahun", "Tahun bertanda * hanya sampai Juli, jadi tampak lebih rendah")
        fig = px.bar(y, x="label", y="revenue", text_auto=".3s")
        fig.update_traces(marker_color=sorot(len(y), iy), textposition="outside", cliponaxis=False)
        st.plotly_chart(tata(fig).update_yaxes(visible=False), width="stretch")
    with g2.container(key="v_g2"):
        judul("Pendapatan per kategori produk")
        fig = px.bar(pc, x="revenue", y="product_category", orientation="h", text_auto=".3s")
        fig.update_traces(marker_color=sorot(len(pc), len(pc) - 1), textposition="outside", cliponaxis=False)
        st.plotly_chart(tata(fig).update_xaxes(visible=False, range=[0, pc.revenue.max() * 1.3]), width="stretch")
    with st.expander("Rincian per bulan dan tabel pertumbuhan"):
        m = s.groupby(["year", "month"]).revenue.sum().reset_index()
        fig = px.line(m, x="month", y="revenue", color=m.year.astype(str), color_discrete_sequence=px.colors.qualitative.T10)
        st.plotly_chart(tata(fig, 300).update_layout(showlegend=True), width="stretch")
        st.markdown("Pertumbuhan dihitung pada bulan yang sama (Jan–Jul 2016 vs Jan–Jul 2015: **+185,51%**). Margin per kategori: " +
                    ", ".join(f"{r.product_category} {r.margin_pct:.0f}%" for r in pc.itertuples()) + ".")
        sa = D.sales_tables(tables)
        st.dataframe(sa["sales_like_for_like"].round(2), width="stretch", hide_index=True)
        st.dataframe(sa["sales_like_for_like_by_category"].round(1), width="stretch", hide_index=True)

# ================================================================== 3. Pelanggan
st.header("3  Analisis pelanggan", anchor="pelanggan")
sv = scores
if ctry:
    sv = sv[sv.country == ctry]
if yr:
    sv = sv[sv.year == yr]
if age_sel:
    sv = sv[sv.age_group.isin(age_sel)]
if sv.empty:
    st.warning("Tidak ada responden untuk pilihan filter ini.")
else:
    p1, p2, p3 = st.columns(3)
    p1.markdown(kartu("Responden survei", f"{len(sv):,}", tip="Jumlah orang yang disurvei sesuai filter"), unsafe_allow_html=True)
    p2.markdown(kartu("Membeli sepeda", f"{int(sv.purchased_bike.sum()):,}", tip="Jumlah responden yang membeli"), unsafe_allow_html=True)
    p3.markdown(kartu("Tingkat pembelian", f"{sv.purchased_bike.mean()*100:.0f}%", tip="Dari 100 responden, berapa yang membeli"), unsafe_allow_html=True)
    st.write("")
    g = sv.groupby("age_group").purchased_bike.agg(["mean", "size"]).reset_index()
    g["rate"] = g["mean"] * 100
    segr = D.segment_table(scores, tables)
    segr = segr[(segr.memadai) & (segr.dimensi.isin(DIM))].copy()
    segr["nama"] = segr.dimensi.map(DIM) + ": " + segr.segmen.astype(str)
    ekstrem = pd.concat([segr.sort_values("tingkat_pembelian_pct", ascending=False).head(4).assign(arah="Tertinggi"),
                         segr.sort_values("tingkat_pembelian_pct").head(4).assign(arah="Terendah")]).sort_values("tingkat_pembelian_pct")
    u1, u2 = st.columns([1, 1.15])
    with u1.container(key="v_u1"):
        judul("Tingkat pembelian per kelompok umur (%)", "Kelompok dengan responden < 30 orang kurang bisa dipercaya")
        fig = px.bar(g, x="age_group", y="rate", text=g.rate.map(lambda v: f"{v:.0f}"))
        fig.update_traces(marker_color=sorot(len(g), int(g.rate.values.argmax())), textposition="outside", cliponaxis=False)
        st.plotly_chart(tata(fig, 330).update_yaxes(visible=False), width="stretch")
    with u2.container(key="v_u2"):
        judul("Segmen dengan tingkat pembelian tertinggi dan terendah (%)", "Biru = tertinggi, oranye = terendah. Hasil pemindaian banyak karakteristik, jadi anggap petunjuk.")
        fig = px.bar(ekstrem, x="tingkat_pembelian_pct", y="nama", orientation="h", color="arah", color_discrete_map={"Tertinggi": BIRU, "Terendah": ORANYE},
                     text=ekstrem.tingkat_pembelian_pct.map(lambda v: f"{v:.0f}"))
        fig.update_traces(textposition="outside", cliponaxis=False)
        st.plotly_chart(tata(fig, 330).update_xaxes(visible=False, range=[0, 80]), width="stretch")

# ================================================================== 4. Prediksi
st.header("4  PREDIKSI: peluang seseorang membeli (model machine learning)", anchor="prediksi")
st.caption("Model Logistic Regression buatan kelompok mempelajari pola dari survei, lalu memberi tiap orang skor peluang membeli 0–100%. Ubah profil dan peluangnya langsung berubah.")
P = get_model()
opsi, rng, region_of, pairs = D.model_options(tables, P)
ct = D.coef_table(P)
ut = scores[scores.split == "uji"]
mm, lift, cal = D.metrics(scores, info)
k4 = K.loc["K4", "aktual"]
kin, khs = st.columns([1.3, 1])
with kin.container(key="v_p1"):
    judul("Profil pelanggan")
    a1, a2 = st.columns(2)
    s_age = a1.slider("Umur", int(rng["age"][0]), int(rng["age"][1]), 40, key="sim_umur")
    s_inc = a2.slider("Income (satuan data)", int(rng["income"][0]), int(rng["income"][1]), 60, step=10, key="sim_income")
    a3, a4, a5 = st.columns(3)
    s_car = a3.slider("Jumlah mobil", 0, int(rng["cars"][1]), 1, key="sim_mobil")
    s_com = a4.selectbox("Jarak ke tempat kerja", opsi["commute_distance"], key="sim_komuter")
    s_occ = a5.selectbox("Pekerjaan", opsi["occupation"], index=3, key="sim_kerja")
    with st.expander("Pengaturan lain (boleh dilewati)"):
        b1, b2, b3, b4 = st.columns(4)
        s_gen = b1.selectbox("Gender", opsi["gender"], key="sim_gender")
        s_mar = b2.selectbox("Status pernikahan", opsi["marital_status"], key="sim_nikah")
        s_edu = b3.selectbox("Pendidikan", opsi["education"], index=0, key="sim_edu")
        s_home = b4.selectbox("Punya rumah", opsi["home_owner"], index=1, key="sim_rumah")
        c1_, c2_, c3_ = st.columns(3)
        s_kid = c1_.slider("Jumlah anak", 0, int(rng["children"][1]), 1, key="sim_anak")
        s_cty = c2_.selectbox("Negara asal", opsi["country"], index=opsi["country"].index("Germany") if "Germany" in opsi["country"] else 0, key="sim_negara")
        s_yr = c3_.selectbox("Tahun survei", [int(v) for v in sorted(scores.year.unique())], index=len(scores.year.unique()) - 2, key="sim_tahun")
ind_v, ind_g, ind_src = D.industry_for(pairs, s_cty, s_yr)
row = {"age": s_age, "income": s_inc, "children": s_kid, "cars": s_car, "year": s_yr,
       "industry_market_value_usd": ind_v, "industry_yoy_growth_pct": ind_g, "gender": s_gen, "marital_status": s_mar,
       "education": s_edu, "occupation": s_occ, "home_owner": s_home, "commute_distance": s_com,
       "region": region_of.get(s_cty, ""), "country": s_cty}
prob, kt = D.predict_one(P, row)
base = float(scores.purchased_bike.mean())
with khs.container(key="v_p2"):
    judul("Hasil prediksi")
    st.metric("Peluang membeli sepeda", f"{prob*100:.0f}%", f"{(prob-base)*100:+.0f} poin vs rata-rata responden ({base*100:.0f}%)", delta_color="off")
    bar = go.Figure(go.Bar(x=[prob * 100], y=[""], orientation="h", marker_color=BIRU if prob >= 0.5 else ORANYE, width=0.5))
    bar.add_vline(x=50, line_color=INK, line_width=2)
    bar.update_xaxes(range=[0, 100], ticksuffix="%")
    st.plotly_chart(tata(bar, 110).update_layout(margin=dict(l=4, r=4, t=4, b=34)), width="stretch")
    st.markdown(f'<div class="cat">Garis hitam = batas 50%. Kesimpulan: <b>{"cenderung membeli" if prob >= 0.5 else "cenderung tidak membeli"}</b>.</div>', unsafe_allow_html=True)
r1, r2 = st.columns(2)
with r1.container(key="v_r1"):
    judul("Pengaruh tiap faktor pada profil ini", "Biru menaikkan peluang, oranye menurunkan")
    top = kt.head(6).copy()
    top["arah"] = top.kontribusi.map(lambda v: "Menaikkan" if v > 0 else "Menurunkan")
    fk = px.bar(top.iloc[::-1], x="kontribusi", y="faktor", orientation="h", color="arah", color_discrete_map={"Menaikkan": BIRU, "Menurunkan": ORANYE})
    st.plotly_chart(tata(fk, 280).update_xaxes(visible=False), width="stretch")
with r2.container(key="v_r2"):
    judul("Faktor paling berpengaruh secara umum", "Dari koefisien model. Hubungan statistik, bukan sebab-akibat")
    cu = ct.reindex(ct.koefisien.abs().sort_values(ascending=False).index).head(8).copy()
    cu["faktor"] = cu.faktor.str.replace(" (per +1 SD)", "", regex=False)
    cu["arah"] = cu.koefisien.map(lambda v: "Menaikkan" if v > 0 else "Menurunkan")
    fc = px.bar(cu.iloc[::-1], x="koefisien", y="faktor", orientation="h", color="arah", color_discrete_map={"Menaikkan": BIRU, "Menurunkan": ORANYE})
    st.plotly_chart(tata(fc, 280).update_xaxes(visible=False), width="stretch")
st.write("")
t = st.columns(4)
t[0].markdown(kartu("Tebakan benar", f"{mm['test_accuracy']*100:.0f}%", "pada 200 data uji", tip="Dari 100 tebakan pada data uji, berapa yang benar"), unsafe_allow_html=True)
t[1].markdown(kartu("Lebih tepat dari acak", "-" if not ok(k4) else f"{k4:.1f}x", "di 20% skor teratas", tip="Pembeli di 20% skor teratas dibanding memilih acak (K4)"), unsafe_allow_html=True)
t[2].markdown(kartu("ROC-AUC", f"{mm['test_roc_auc']:.2f}", "0,5 acak · 1 sempurna", tip="Kemampuan memisahkan pembeli dari bukan pembeli"), unsafe_allow_html=True)
t[3].markdown(kartu("Data uji", "200", "orang, tidak dipakai melatih", tip="Responden yang tidak dipakai saat model dilatih"), unsafe_allow_html=True)
st.caption("Kemampuan model sedang: berguna untuk mengurutkan prospek, belum cukup untuk memutuskan sendiri. Uji dulu (A/B test) sebelum keputusan besar.")
with st.container(key="v_p5"):
    judul("Prospek yang sebaiknya dihubungi lebih dulu", "Responden data uji dengan skor di 20% teratas; 10 teratas ditampilkan")
    if ut.empty:
        st.info("Pembagian data uji tidak bisa diverifikasi, jadi daftar prospek tidak ditampilkan.")
    else:
        pr = ut[ut.score >= float(ut.score.quantile(0.8))]
        if ctry:
            pr = pr[pr.country == ctry]
        if yr:
            pr = pr[pr.year == yr]
        if age_sel:
            pr = pr[pr.age_group.isin(age_sel)]
        if pr.empty:
            st.warning("Tidak ada prospek untuk pilihan filter ini.")
        else:
            st.markdown(f'<div class="cat" style="margin-bottom:.4rem">{len(pr)} prospek. Yang benar-benar membeli: {pr.purchased_bike.mean()*100:.0f}% (rata-rata semua data uji {ut.purchased_bike.mean()*100:.0f}%).</div>', unsafe_allow_html=True)
            tb = pr.sort_values("score", ascending=False).head(10)[["country", "year", "age_group", "gender", "income", "score", "purchased_bike"]].copy()
            tb["purchased_bike"] = tb.purchased_bike.map({1: "Ya", 0: "Tidak"})
            tb["score"] = (tb.score * 100).round(0).astype(int).astype(str) + "%"
            st.dataframe(tb.rename(columns={"country": "Negara", "year": "Tahun", "age_group": "Kelompok umur", "gender": "Gender", "income": "Income",
                                            "score": "Skor", "purchased_bike": "Benar membeli?"}), width="stretch", hide_index=True)
with st.expander("Detail teknis model"):
    st.caption("Model 03: Logistic Regression. Pembagian data dipastikan sama dengan notebook 03 lewat akurasi 65,5% dan ROC-AUC 0,7385.")
    d1, d2, d3, d4 = st.columns(4)
    d1.metric("Akurasi", f"{mm['test_accuracy']*100:.1f}%", f"pembanding mayoritas {mm['test_majority_baseline']*100:.1f}%", delta_color="off")
    d2.metric("ROC-AUC", f"{mm['test_roc_auc']:.4f}")
    d3.metric("Lift 20% teratas", "-" if not ok(k4) else f"{k4:.2f}x", f"CI 95% {mm['lift_top20_bootstrap_ci95'][0]:.2f}–{mm['lift_top20_bootstrap_ci95'][1]:.2f}", delta_color="off")
    d4.metric("Brier score", f"{mm['test_brier']:.3f}", help="Makin kecil makin baik")
    if len(lift):
        e1, e2 = st.columns(2)
        f1 = px.bar(lift, x="desil", y="tingkat_aktual")
        f1.update_traces(marker_color=BIRU)
        f1.add_hline(y=mm["test_base_rate"], line_dash="dash", line_color=MUTED)
        e1.markdown("**Tingkat pembelian per kelompok skor (1 = tertinggi)**")
        e1.plotly_chart(tata(f1).update_layout(yaxis_tickformat=".0%"), width="stretch")
        f2 = go.Figure()
        f2.add_trace(go.Scatter(x=[0] + lift.populasi_kumulatif_pct.tolist(), y=[0] + lift.pembeli_kumulatif_pct.tolist(), name="Model", line=dict(color=BIRU)))
        f2.add_trace(go.Scatter(x=[0, 100], y=[0, 100], name="Acak", line=dict(color="#BDBDBD", dash="dash")))
        e2.markdown("**Kurva gain: % pembeli terjangkau vs % populasi dihubungi**")
        e2.plotly_chart(tata(f2).update_layout(showlegend=True), width="stretch")
        f3 = go.Figure()
        f3.add_trace(go.Scatter(x=cal.rata_prediksi, y=cal.rate_aktual, mode="markers+lines", name="Model", line=dict(color=BIRU)))
        f3.add_trace(go.Scatter(x=[0, 1], y=[0, 1], name="Kalibrasi sempurna", line=dict(color="#BDBDBD", dash="dash")))
        st.markdown("**Kalibrasi: probabilitas prediksi vs kenyataan**")
        st.plotly_chart(tata(f3).update_layout(showlegend=True), width="stretch")
    st.markdown("**Tabel koefisien**")
    st.dataframe(ct.reindex(ct.koefisien.abs().sort_values(ascending=False).index).head(10)
                 .rename(columns={"faktor": "Faktor", "koefisien": "Koefisien", "odds_ratio": "Odds ratio"}).round(3), width="stretch", hide_index=True)
    st.info("Sampel uji hanya 200, jadi ketidakpastiannya besar. Skor data latih tidak dipakai untuk menilai model. Belum ada skor out-of-fold maupun skor untuk prospek baru. "
            "Model dipilih berdasarkan data uji sehingga bisa bias; validasi silang disarankan (docs/REKOMENDASI_TERPISAH.md).")

# ================================================================== 5. Saran
st.header("5  Rekomendasi: apa yang sebaiknya dilakukan?", anchor="saran")
SARAN = [
    ("Uji coba promosi lebih dulu pada orang yang punya 0–1 mobil",
     "Tingkat pembelian 58,9% (n=514) vs 36,6% pada 2+ mobil (n=486): selisih 22,3 poin",
     "Tingkat respons kelompok uji vs kontrol; selisih ≥ 10 poin"),
    ("Urutkan prospek dengan skor model, hubungi 20% teratas lebih dulu, tetapi uji A/B dahulu",
     "Lift 1,82x pada 20% teratas (bootstrap 1,52–2,06); menjangkau 36,5% pembeli (acak 20%); n uji hanya 200",
     "Lift pada uji lapangan; validasi silang 5-lipat"),
    ("Tinjau ulang definisi segmen prioritas, karena income bukan pembeda yang kuat",
     "Segmen income ≥ 60: 49,2% (target 55%); pita income 40,1% / 49,8% / 47,9% / 52,8%",
     "K3 dihitung ulang pada definisi baru yang ditetapkan sebelum melihat hasil"),
    ("Kurangi promosi massal ke kelompok Seniors (64+) dan orang dengan jarak kerja lebih dari 10 mil",
     "Seniors 28,8% (n=59); >10 mil 29,7% (n=111) vs rata-rata 48,1%",
     "Tingkat pembelian per kelompok; K2 ≤ 10 poin"),
    ("Baca pertumbuhan penjualan dengan hati-hati",
     "+185,51% (Jan–Jul 2016 vs 2015) sebagian besar efek komposisi: Bikes +92,6%, Accessories/Clothing dari basis sangat kecil",
     "Laporkan YoY setara bulan per kategori"),
]
with st.container(key="v_saran"):
    st.markdown('<table class="saran"><tr><th>#</th><th>Saran</th><th>Alasan (dari data)</th><th>Cara memantau</th></tr>' + "".join(
        f'<tr><td class="n">{i}</td><td class="a">{a}</td><td>{b}</td><td>{c}</td></tr>' for i, (a, b, c) in enumerate(SARAN, 1)) + "</table>", unsafe_allow_html=True)

# ================================================================== catatan teknis
with st.expander("Catatan teknis: arti istilah, cek data, dan keterbatasan"):
    st.markdown("""
**Arti istilah**
- **KPI:** angka penentu apakah tujuan tercapai. **Revenue:** pendapatan. **Profit:** laba. **Margin:** laba dibagi pendapatan.
- **Skor atau peluang membeli:** angka 0–100% dari model, makin tinggi makin mungkin membeli.
- **Data uji:** 200 responden yang tidak dipakai saat model dilatih, supaya penilaiannya adil.
- **Lift:** berapa kali lebih banyak pembeli pada kelompok skor tertinggi dibanding memilih acak.

**Dua sumber data yang tidak dicampur:** survei pelanggan (1.000 responden, untuk KPI K1–K5 dan bagian 3–4) dan data penjualan (112.034 transaksi, untuk bagian 2).
""")
    st.markdown("**Cek data: kesesuaian dengan star schema kelompok**")
    prob_skema = D.L.check_schema(tables)
    if prob_skema:
        st.error(str(prob_skema))
    else:
        st.success("Enam tabel sesuai skema: 4 dimensi dan 2 fakta, nama serta urutan kolom sama.")
    st.dataframe(pd.DataFrame({"Tabel": list(tables), "Baris": [len(v) for v in tables.values()],
                               "Diharapkan": [D.C.EXPECTED_ROWS[k] for k in tables]}), hide_index=True, width="stretch")
    pairs_, conflict = D.L.industry_pairs(tables)
    st.write(f"Pasangan negara-tahun untuk nilai industri: **{len(pairs_)}**, konflik nilai: **{len(conflict)}**.")
    st.markdown("**Tabel lengkap KPI**")
    st.dataframe(kp[["kpi_id", "kpi", "aktual", "target", "gap", "arah", "status", "n", "rekomendasi", "catatan"]].rename(columns={
        "kpi_id": "ID", "kpi": "Indikator", "aktual": "Aktual", "target": "Target", "gap": "Selisih", "arah": "Arah",
        "status": "Status", "n": "n", "rekomendasi": "Rekomendasi", "catatan": "Catatan"}).round(2), width="stretch", hide_index=True)
    st.markdown("**Konteks penjualan (C1 dan C2)**")
    for i in ["C1", "C2"]:
        r = K.loc[i]
        st.markdown(f"- {i} {r.kpi}: {r.aktual:.1f}% (target {r.target:.1f}%), status {r.status}")
    st.caption("Keterbatasan: survei historis tidak membuktikan dampak kampanye, dan tidak ada ID pelanggan lintas transaksi sehingga retensi, churn, dan pembelian ulang "
               "tidak bisa diukur. Angka penjualan dihitung per baris transaksi (order_id tidak tersedia). Perbedaan segmen ditemukan secara eksploratif.")
