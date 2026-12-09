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


def _sezon_indir(lig_kodu: str, sezon_kodu: str) -> pd.DataFrame:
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
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=8) as ex:
        parcalar = list(ex.map(lambda k: _sezon_indir(lig_kodu, k[1]), sezon_kodlari()))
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



def pazarlar(m: pd.DataFrame, a: str, b: str) -> dict:
    """Her bahis için tuttu/tutmadı serisi (a = Takım 1 açısından)."""
    if m.empty:
        return {}
    s = istatistik(m, a)
    iy_ok = s["iy"].notna()
    kg = (s["a_gol"] > 0) & (s["b_gol"] > 0)
    p = {
        f"MS 1 ({a} kazanır)": s["ms_s"] == "1",
        "MS X (beraberlik)": s["ms_s"] == "X",
        f"MS 2 ({b} kazanır)": s["ms_s"] == "2",
        f"Çifte şans 1X ({a} kaybetmez)": s["ms_s"] != "2",
        f"Çifte şans X2 ({b} kaybetmez)": s["ms_s"] != "1",
        "KG Var": kg, "KG Yok": ~kg,
        "MS 1.5 Üst": s["top"] > 1.5, "MS 1.5 Alt": s["top"] < 1.5,
        "MS 2.5 Üst": s["top"] > 2.5, "MS 2.5 Alt": s["top"] < 2.5,
        "MS 3.5 Üst": s["top"] > 3.5, "MS 3.5 Alt": s["top"] < 3.5,
        "İY 0.5 Üst": (s["iy"] > 0.5).where(iy_ok), "İY 0.5 Alt": (s["iy"] < 0.5).where(iy_ok),
        "İY 1.5 Üst": (s["iy"] > 1.5).where(iy_ok), "İY 1.5 Alt": (s["iy"] < 1.5).where(iy_ok),
        f"İY 1 ({a} önde)": (s["iy_s"] == "1").where(iy_ok),
        "İY X (berabere)": (s["iy_s"] == "X").where(iy_ok),
        f"İY 2 ({b} önde)": (s["iy_s"] == "2").where(iy_ok),
    }
    return {k: v.astype("float").dropna() for k, v in p.items()}


def adaylar(h2h: pd.DataFrame, fa: pd.DataFrame, fb: pd.DataFrame, a: str, b: str) -> list:
    """[(bahis, h2h_oran, tuttu, toplam, form_oran)] en güçlüden zayıfa."""
    if h2h.empty:
        return []
    ph = pazarlar(h2h, a, b)
    # form: Takım 1'in son maçları (kendi açısından) + Takım 2'nin son maçları (ters çevrilmiş)
    pa = pazarlar(fa, a, "Rakip") if not fa.empty else {}
    pb = pazarlar(fb, b, "Rakip") if not fb.empty else {}

    def cek(p, anahtar):
        return p[anahtar].mean() if anahtar in p and len(p[anahtar]) else None

    def form_yuzde(ad):
        if ad.startswith("MS 1 "):
            x, y = cek(pa, f"MS 1 ({a} kazanır)"), cek(pb, "MS 2 (Rakip kazanır)")
        elif ad.startswith("MS 2 "):
            x, y = cek(pa, "MS 2 (Rakip kazanır)"), cek(pb, f"MS 1 ({b} kazanır)")
        elif ad.startswith("Çifte şans 1X"):
            x, y = cek(pa, f"Çifte şans 1X ({a} kaybetmez)"), cek(pb, "Çifte şans X2 (Rakip kaybetmez)")
        elif ad.startswith("Çifte şans X2"):
            x, y = cek(pa, "Çifte şans X2 (Rakip kaybetmez)"), cek(pb, f"Çifte şans 1X ({b} kaybetmez)")
        elif ad.startswith("İY 1 "):
            x, y = cek(pa, f"İY 1 ({a} önde)"), cek(pb, "İY 2 (Rakip önde)")
        elif ad.startswith("İY 2 "):
            x, y = cek(pa, "İY 2 (Rakip önde)"), cek(pb, f"İY 1 ({b} önde)")
        else:
            x, y = cek(pa, ad), cek(pb, ad)
        vals = [v for v in (x, y) if v is not None]
        return sum(vals) / len(vals) if vals else None

    sirali = sorted(((k, v.mean(), int(v.sum()), len(v), form_yuzde(k)) for k, v in ph.items() if len(v)),
                    key=lambda t: t[1], reverse=True)
    # çok bariz/oynanmayan (1.5 üst gibi) olanları değil, anlamlı olanları öne al
    bariz = {"MS 1.5 Üst", "İY 0.5 Üst"}
    return [t for t in sirali if t[0] not in bariz] + [t for t in sirali if t[0] in bariz]


def en_belirgin(h2h: pd.DataFrame, fa: pd.DataFrame, fb: pd.DataFrame, a: str, b: str):
    n = len(h2h)
    if n < 4:
        st.warning(f"Aralarında sadece {n} maç var, yorum yapmak için az. Form sekmelerine de bak.")
        if n == 0:
            return
    sirali = adaylar(h2h, fa, fb, a, b)
    st.markdown("### 🎯 Bu maçta en belirgin")
    st.caption(f"Son {h2h['Sezon'].nunique()} sezonda aralarındaki {n} maça göre. "
               f"Form = iki takımın son maçlarındaki oran.")
    for i, (ad, oran, tut, top, f) in enumerate(sirali[:5]):
        if f is None:
            form_txt = ""
        elif f >= 0.5:
            form_txt = f" · form da destekliyor (%{100 * f:.0f}) ✅"
        else:
            form_txt = f" · ama form zayıf (%{100 * f:.0f}) ⚠️"
        if i == 0:
            st.success(f"**{ad}** — %{100 * oran:.0f} ({tut}/{top} maç){form_txt}")
        else:
            st.write(f"{i + 1}. **{ad}** — %{100 * oran:.0f} ({tut}/{top}){form_txt}")
    st.divider()


# ---------------- GÜNÜN MAÇLARI ----------------
from zoneinfo import ZoneInfo

TR = ZoneInfo("Europe/Istanbul")
UK = ZoneInfo("Europe/London")
KOD_LIG = {v: k for k, v in LIGLER.items()}


@st.cache_data(ttl=3 * 3600, show_spinner=False)
def fikstur() -> pd.DataFrame:
    """football-data.co.uk'un önümüzdeki günlerin maç listesi."""
    try:
        r = requests.get("https://www.football-data.co.uk/fixtures.csv", timeout=20,
                         headers={"User-Agent": "Mozilla/5.0"})
        if r.status_code != 200:
            return pd.DataFrame()
        df = pd.read_csv(io.BytesIO(r.content), encoding="utf-8-sig", on_bad_lines="skip")
    except Exception:
        return pd.DataFrame()
    df.columns = [str(c).strip().lstrip("\ufeff") for c in df.columns]
    if not all(c in df.columns for c in ["Div", "Date", "HomeTeam", "AwayTeam"]):
        return pd.DataFrame()
    df = df[df["Div"].isin(KOD_LIG.keys())].copy()
    saat = df["Time"].fillna("00:00").astype(str) if "Time" in df.columns else "00:00"
    uk = pd.to_datetime(df["Date"].astype(str) + " " + saat, dayfirst=True, format="mixed", errors="coerce")
    df["TR"] = uk.dt.tz_localize(UK, ambiguous="NaT", nonexistent="NaT").dt.tz_convert(TR)
    df = df.dropna(subset=["TR"])
    df["Gun"] = df["TR"].dt.date
    df["HomeTeam"] = df["HomeTeam"].astype(str).str.strip()
    df["AwayTeam"] = df["AwayTeam"].astype(str).str.strip()
    return df.sort_values("TR")


GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]


def gunun_maclari_sayfasi():
    st.caption("O gün oynanacak maçları tarar, her maçta en belirgin bahsi bulur ve en güçlüleri sıralar.")
    with st.spinner("Maç listesi alınıyor…"):
        fx = fikstur()
    if fx.empty:
        st.error("Maç listesi alınamadı. Biraz sonra tekrar dene.")
        st.stop()

    gunler = sorted(fx["Gun"].unique())
    bugun = dt.datetime.now(TR).date()
    gunler = [g for g in gunler if g >= bugun] or gunler
    gun = st.selectbox("Gün", gunler,
                       format_func=lambda g: f"{g.strftime('%d.%m.%Y')} {GUNLER[g.weekday()]} "
                                             f"({(fx['Gun'] == g).sum()} maç)")
    c1, c2 = st.columns(2)
    min_mac = c1.slider("En az kaç eski maç olsun", 3, 15, 6,
                        help="İki takım arasında bundan az maç varsa o maçı listeye almaz.")
    kac = c2.slider("Kaç öneri gösterilsin", 5, 30, 15)
    sezon_sayisi = st.slider("Kaç sezon geriye bakılsın", 3, SEZON_SAYISI, SEZON_SAYISI)

    gunluk = fx[fx["Gun"] == gun]
    ligler = sorted(gunluk["Div"].unique())
    veriler = {}
    bar = st.progress(0.0, text="Liglerin geçmiş maçları yükleniyor…")
    for i, kod in enumerate(ligler):
        veriler[kod] = lig_verisi(kod)
        bar.progress((i + 1) / len(ligler), text=f"{KOD_LIG[kod]} yüklendi")
    bar.empty()

    sonuc, az_veri = [], []
    for _, mac in gunluk.iterrows():
        df = veriler.get(mac["Div"], pd.DataFrame())
        if df.empty:
            continue
        df = df[df["Sezon"].isin(sorted(df["Sezon"].unique(), reverse=True)[:sezon_sayisi])]
        a, b = mac["HomeTeam"], mac["AwayTeam"]
        h2h = df[((df["HomeTeam"] == a) & (df["AwayTeam"] == b)) | ((df["HomeTeam"] == b) & (df["AwayTeam"] == a))]
        etiket = f"{a} – {b}"
        if len(h2h) < min_mac:
            az_veri.append(f"{mac['TR'].strftime('%H:%M')} {etiket} ({len(h2h)} eski maç)")
            continue
        fa = df[(df["HomeTeam"] == a) | (df["AwayTeam"] == a)].head(10)
        fb = df[(df["HomeTeam"] == b) | (df["AwayTeam"] == b)].head(10)
        for ad, oran, tut, top, form in adaylar(h2h, fa, fb, a, b):
            if ad in ("MS 1.5 Üst", "İY 0.5 Üst"):
                continue
            if form is None or form < 0.5:
                continue  # form ters gösteriyorsa önerme
            puan = 0.6 * oran + 0.4 * form
            sonuc.append({
                "Saat": mac["TR"].strftime("%H:%M"), "Lig": KOD_LIG[mac["Div"]], "Maç": etiket,
                "Bahis": ad, "Geçmiş": f"%{100 * oran:.0f} ({tut}/{top})", "Form": f"%{100 * form:.0f}",
                "Güç": round(100 * puan), "_mac": etiket,
            })
            break  # her maçtan sadece en belirgin bahis

    if not sonuc:
        st.info("Bu gün için yeterli geçmişi olan maç bulunamadı. 'En az kaç eski maç' ayarını düşürmeyi dene.")
    else:
        tablo = pd.DataFrame(sonuc).sort_values("Güç", ascending=False).head(kac)
        st.markdown(f"### 🔥 {gun.strftime('%d.%m')} {GUNLER[gun.weekday()]} – en güçlü {len(tablo)} öneri")
        en = tablo.iloc[0]
        st.success(f"**{en['Maç']}** ({en['Saat']}) → **{en['Bahis']}** · geçmiş {en['Geçmiş']}, form {en['Form']}")
        st.dataframe(tablo.drop(columns=["_mac"]), hide_index=True, width="stretch")
        st.caption("Güç = %60 aralarındaki geçmiş maçlar + %40 iki takımın son 10 maçlık formu. "
                   "Her maçtan sadece en belirgin bahis alınır, form ters gösteriyorsa maç listeye girmez.")
        st.warning("Kuponda ihtimaller çarpılır: 5 maçlık %80'lik kupon bile ancak %33 ihtimalle tutar. "
                   "Tekli ya da 2-3'lü oynamak daha akıllıca.")
    if az_veri:
        with st.expander(f"Geçmişi az olduğu için atlanan {len(az_veri)} maç"):
            st.write("\n".join(f"- {x}" for x in az_veri))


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

    fa = d[(d["HomeTeam"] == a) | (d["AwayTeam"] == a)].head(form_n)
    fb = d[(d["HomeTeam"] == b) | (d["AwayTeam"] == b)].head(form_n)
    en_belirgin(h2h, fa, fb, a, b)

    sekme1, sekme2, sekme3 = st.tabs(["🤝 Tüm yüzdeler", f"📈 {a} formu", f"📈 {b} formu"])
    with sekme1:
        goster(h2h, a, b, f"{a} – {b}")
    with sekme2:
        goster(fa, a, None, f"{a} · son {len(fa)} maç")
    with sekme3:
        goster(fb, b, None, f"{b} · son {len(fb)} maç")

    st.caption("⚠️ Geçmiş istatistiktir, garanti değildir. Sadece lig maçlarını kapsar (kupa ve Avrupa maçları yok).")


# ---------------- ANA SAYFA ----------------
st.title("📊 İddia İstatistik")
spor = st.radio("Spor", ["📅 Günün maçları", "⚽ Futbol", "🏀 Basketbol"], horizontal=True, label_visibility="collapsed")
if spor.startswith("📅"):
    gunun_maclari_sayfasi()
elif spor.startswith("⚽"):
    futbol_sayfasi()
else:
    from basket import basketbol_sayfasi
    basketbol_sayfasi()
