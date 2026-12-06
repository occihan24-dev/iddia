"""
İddia İstatistik Programı – Futbol
Kaynak: football-data.co.uk (ücretsiz CSV, maç sonu + ilk yarı skorları)
"""
import io
import datetime as dt

import pandas as pd
import requests
import streamlit as st

st.set_page_config(page_title="İddia İstatistik", page_icon="📊", layout="centered")

LIGLER = {
    "Türkiye Süper Lig": "T1",
    "İngiltere Premier Lig": "E0",
    "İngiltere Championship": "E1",
    "İspanya La Liga": "SP1",
    "İtalya Serie A": "I1",
    "Almanya Bundesliga": "D1",
    "Fransa Ligue 1": "F1",
    "Hollanda Eredivisie": "N1",
    "Portekiz Liga": "P1",
    "Belçika Pro Lig": "B1",
    "Yunanistan Süper Lig": "G1",
    "İskoçya Premiership": "SC0",
}
SEZON_SAYISI = 15


def sezon_kodlari(n=SEZON_SAYISI):
    bugun = dt.date.today()
    bas = bugun.year if bugun.month >= 7 else bugun.year - 1
    kodlar = []
    for y in range(bas, bas - n, -1):
        kodlar.append((f"{y}-{y + 1}", f"{y % 100:02d}{(y + 1) % 100:02d}"))
    return kodlar


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def sezon_indir(lig_kodu: str, sezon_kodu: str) -> pd.DataFrame:
    url = f"https://www.football-data.co.uk/mmz4281/{sezon_kodu}/{lig_kodu}.csv"
    try:
        r = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
        if r.status_code != 200 or len(r.content) < 100:
            return pd.DataFrame()
        df = pd.read_csv(io.BytesIO(r.content), encoding="latin-1", on_bad_lines="skip")
    except Exception:
        return pd.DataFrame()
    gerekli = ["Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG"]
    if not all(c in df.columns for c in gerekli):
        return pd.DataFrame()
    for c in ["HTHG", "HTAG"]:
        if c not in df.columns:
            df[c] = pd.NA
    df = df[gerekli + ["HTHG", "HTAG"]].dropna(subset=["HomeTeam", "AwayTeam", "FTHG", "FTAG"])
    df["Tarih"] = pd.to_datetime(df["Date"], dayfirst=True, format="mixed", errors="coerce")
    df["Sezon"] = sezon_kodu
    return df


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def lig_verisi(lig_kodu: str) -> pd.DataFrame:
    parcalar = [sezon_indir(lig_kodu, kod) for _, kod in sezon_kodlari()]
    parcalar = [p for p in parcalar if not p.empty]
    if not parcalar:
        return pd.DataFrame()
    df = pd.concat(parcalar, ignore_index=True)
    for c in ["FTHG", "FTAG", "HTHG", "HTAG"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["HomeTeam"] = df["HomeTeam"].astype(str).str.strip()
    df["AwayTeam"] = df["AwayTeam"].astype(str).str.strip()
    return df.sort_values("Tarih", ascending=False).reset_index(drop=True)


def yuzde(seri) -> str:
    seri = seri.dropna()
    if len(seri) == 0:
        return "-"
    return f"%{100 * seri.mean():.0f}  ({int(seri.sum())}/{len(seri)})"


def istatistik(m: pd.DataFrame, a: str) -> dict:
    """m: maçlar, a: perspektif takımı (galibiyet bu takıma göre)"""
    ev = m["HomeTeam"] == a
    a_gol = m["FTHG"].where(ev, m["FTAG"])
    b_gol = m["FTAG"].where(ev, m["FTHG"])
    top = m["FTHG"] + m["FTAG"]
    iy_a = m["HTHG"].where(ev, m["HTAG"])
    iy_b = m["HTAG"].where(ev, m["HTHG"])
    iy = m["HTHG"] + m["HTAG"]
    iy_var = iy.notna()
    ky = (top - iy).where(iy_var)

    def sonuc(x, y):
        return pd.Series(["1" if p > q else ("X" if p == q else "2") if pd.notna(p) and pd.notna(q) else None
                          for p, q in zip(x, y)], index=m.index)

    iy_s = sonuc(iy_a, iy_b)
    ms_s = sonuc(a_gol, b_gol)
    iyms = (iy_s + "/" + ms_s).where(iy_var)

    return {
        "a_gol": a_gol, "b_gol": b_gol, "top": top, "iy": iy, "ky": ky,
        "iyms": iyms, "ms_s": ms_s, "iy_s": iy_s,
    }


def goster(m: pd.DataFrame, a: str, b: str | None, baslik: str):
    if m.empty:
        st.info("Bu seçimle maç bulunamadı.")
        return
    s = istatistik(m, a)
    n = len(m)
    st.markdown(f"### {baslik}  \n**{n} maç** · ort. **{s['top'].mean():.2f} gol** "
                f"(İY {s['iy'].mean():.2f})")

    c1, c2, c3 = st.columns(3)
    rakip = b if b else "Rakip"
    c1.metric(f"{a} kazandı", f"%{100 * (s['ms_s'] == '1').mean():.0f}")
    c2.metric("Beraberlik", f"%{100 * (s['ms_s'] == 'X').mean():.0f}")
    c3.metric(f"{rakip} kazandı", f"%{100 * (s['ms_s'] == '2').mean():.0f}")

    satirlar = [
        ("MS 0.5 Üst", s["top"] > 0.5), ("MS 1.5 Üst", s["top"] > 1.5),
        ("MS 2.5 Üst", s["top"] > 2.5), ("MS 3.5 Üst", s["top"] > 3.5),
        ("MS 4.5 Üst", s["top"] > 4.5),
        ("KG Var", (s["a_gol"] > 0) & (s["b_gol"] > 0)),
        ("İY 0.5 Üst", (s["iy"] > 0.5).where(s["iy"].notna())),
        ("İY 1.5 Üst", (s["iy"] > 1.5).where(s["iy"].notna())),
        ("İY 2.5 Üst", (s["iy"] > 2.5).where(s["iy"].notna())),
        ("2. Yarı 0.5 Üst", (s["ky"] > 0.5).where(s["ky"].notna())),
        ("2. Yarı 1.5 Üst", (s["ky"] > 1.5).where(s["ky"].notna())),
        ("2. yarı daha çok gol", (s["ky"] > s["iy"]).where(s["ky"].notna())),
        (f"{a} gol attı", s["a_gol"] > 0),
        (f"{rakip} gol attı", s["b_gol"] > 0),
        (f"{a} 1.5 Üst", s["a_gol"] > 1.5),
        (f"{rakip} 1.5 Üst", s["b_gol"] > 1.5),
        (f"İY {a} önde", (s["iy_s"] == "1").where(s["iy"].notna())),
        ("İY berabere", (s["iy_s"] == "X").where(s["iy"].notna())),
        (f"İY {rakip} önde", (s["iy_s"] == "2").where(s["iy"].notna())),
    ]
    tablo = pd.DataFrame(
        [(ad, yuzde(seri.astype("float"))) for ad, seri in satirlar],
        columns=["Bahis", "Tuttu"],
    )
    st.dataframe(tablo, hide_index=True, width="stretch")

    iyms = s["iyms"].dropna()
    if len(iyms):
        with st.expander(f"İY/MS dağılımı (1 = {a})"):
            d = (iyms.value_counts(normalize=True) * 100).round(0).astype(int)
            st.dataframe(pd.DataFrame({"İY/MS": d.index, "%": d.values}),
                         hide_index=True, width="stretch")

    with st.expander("Skor dağılımı"):
        skor = (m["FTHG"].astype(int).astype(str) + "-" + m["FTAG"].astype(int).astype(str))
        etiket = m["HomeTeam"] + " " + skor + " " + m["AwayTeam"]
        d = (s["a_gol"].astype(int).astype(str) + "-" + s["b_gol"].astype(int).astype(str)).value_counts()
        st.caption(f"Skorlar {a} açısından ({a}-{rakip})")
        st.dataframe(pd.DataFrame({"Skor": d.index, "Kaç kez": d.values}),
                     hide_index=True, width="stretch")

    with st.expander("Maç listesi", expanded=bool(b)):
        liste = pd.DataFrame({
            "Tarih": m["Tarih"].dt.strftime("%d.%m.%Y"),
            "Ev": m["HomeTeam"],
            "Skor": m["FTHG"].astype(int).astype(str) + "-" + m["FTAG"].astype(int).astype(str),
            "İY": m["HTHG"].astype("Int64").astype(str) + "-" + m["HTAG"].astype("Int64").astype(str),
            "Dep": m["AwayTeam"],
        })
        liste["İY"] = liste["İY"].replace("<NA>-<NA>", "-")
        st.dataframe(liste, hide_index=True, width="stretch")


# ---------------- FUTBOL ARAYÜZ ----------------
def futbol_sayfasi():
    st.caption("Son 15 sezon · maç sonu ve ilk yarı skorları · kaynak: football-data.co.uk")

    lig_adi = st.selectbox("Lig", list(LIGLER.keys()))
    with st.spinner("Veriler indiriliyor (ilk açılışta 10-20 sn sürebilir)…"):
        df = lig_verisi(LIGLER[lig_adi])

    if df.empty:
        st.error("Veri indirilemedi. Biraz sonra tekrar dene.")
        st.stop()

    takimlar = sorted(set(df["HomeTeam"]) | set(df["AwayTeam"]))


    def varsayilan(ad):
        return takimlar.index(ad) if ad in takimlar else 0


    c1, c2 = st.columns(2)
    a = c1.selectbox("Takım 1", takimlar, index=varsayilan("Besiktas"))
    b = c2.selectbox("Takım 2", takimlar, index=varsayilan("Galatasaray"))

    with st.expander("Filtreler"):
        sezonlar = sorted(df["Sezon"].unique(), reverse=True)
        kac_sezon = st.slider("Kaç sezon geriye gidilsin", 1, len(sezonlar), len(sezonlar))
        saha = st.radio("Saha", ["Hepsi", f"Sadece Takım 1 evinde", f"Sadece Takım 2 evinde"],
                        horizontal=True)
        form_n = st.slider("Form için son kaç maç", 5, 30, 10)

    secili_sezonlar = sezonlar[:kac_sezon]
    d = df[df["Sezon"].isin(secili_sezonlar)]

    if a == b:
        st.warning("İki farklı takım seç.")
        st.stop()

    h2h = d[((d["HomeTeam"] == a) & (d["AwayTeam"] == b)) | ((d["HomeTeam"] == b) & (d["AwayTeam"] == a))]
    if saha.startswith("Sadece Takım 1"):
        h2h = h2h[h2h["HomeTeam"] == a]
    elif saha.startswith("Sadece Takım 2"):
        h2h = h2h[h2h["HomeTeam"] == b]

    sekme1, sekme2, sekme3 = st.tabs(["🤝 Aralarındaki maçlar", f"📈 {a} formu", f"📈 {b} formu"])
    with sekme1:
        goster(h2h, a, b, f"{a} – {b}")
    with sekme2:
        fa = d[(d["HomeTeam"] == a) | (d["AwayTeam"] == a)].head(form_n)
        goster(fa, a, None, f"{a} · son {len(fa)} maç")
    with sekme3:
        fb = d[(d["HomeTeam"] == b) | (d["AwayTeam"] == b)].head(form_n)
        goster(fb, b, None, f"{b} · son {len(fb)} maç")

    st.caption("⚠️ Geçmiş istatistiktir, garanti değildir. Sadece lig maçlarını kapsar (kupa ve Avrupa maçları yok).")


# ---------------- ANA SAYFA ----------------
st.title("📊 İddia İstatistik")
spor = st.radio("Spor", ["⚽ Futbol", "🏀 Basketbol"], horizontal=True, label_visibility="collapsed")
if spor.startswith("⚽"):
    futbol_sayfasi()
else:
    from basket import basketbol_sayfasi
    basketbol_sayfasi()
