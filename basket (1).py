"""
Basketbol bölümü – EuroLeague + EuroCup
Kaynak: EuroLeague resmi API (çeyrek skorları dahil, ücretsiz)
"""
import datetime as dt

import pandas as pd
import requests
import streamlit as st

KUPALAR = {"E": "EuroLeague", "U": "EuroCup"}
SEZON_SAYISI = 16


def sezon_yillari():
    bugun = dt.date.today()
    bas = bugun.year if bugun.month >= 8 else bugun.year - 1
    return list(range(bas, bas - SEZON_SAYISI, -1))


def sezon_indir(kupa: str, yil: int) -> list:
    url = f"https://api-live.euroleague.net/v2/competitions/{kupa}/seasons/{kupa}{yil}/games"
    try:
        r = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
        if r.status_code != 200:
            return []
        oyunlar = r.json().get("data", [])
    except Exception:
        return []

    satirlar = []
    for g in oyunlar:
        if not g.get("played"):
            continue
        try:
            ev, dep = g["local"], g["road"]
            pe, pd_ = ev.get("partials") or {}, dep.get("partials") or {}
            e_uz = sum(v for v in (pe.get("extraPeriods") or {}).values() if isinstance(v, (int, float)))
            d_uz = sum(v for v in (pd_.get("extraPeriods") or {}).values() if isinstance(v, (int, float)))
            satirlar.append({
                "Tarih": g.get("date"),
                "Kupa": KUPALAR[kupa],
                "Sezon": f"{yil}-{(yil + 1) % 100:02d}",
                "Asama": (g.get("phaseType") or {}).get("name", ""),
                "EvKod": ev["club"]["code"], "Ev": ev["club"]["name"],
                "DepKod": dep["club"]["code"], "Dep": dep["club"]["name"],
                "EvSkor": ev["score"], "DepSkor": dep["score"],
                "E1": pe.get("partials1"), "E2": pe.get("partials2"),
                "E3": pe.get("partials3"), "E4": pe.get("partials4"), "EUz": e_uz,
                "D1": pd_.get("partials1"), "D2": pd_.get("partials2"),
                "D3": pd_.get("partials3"), "D4": pd_.get("partials4"), "DUz": d_uz,
            })
        except Exception:
            continue
    return satirlar


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def tum_veri(kupalar: tuple) -> pd.DataFrame:
    from concurrent.futures import ThreadPoolExecutor
    isler = [(k, y) for k in kupalar for y in sezon_yillari()]
    satirlar = []
    with ThreadPoolExecutor(max_workers=8) as ex:
        for parca in ex.map(lambda ky: sezon_indir(*ky), isler):
            satirlar += parca
    if not satirlar:
        return pd.DataFrame()
    df = pd.DataFrame(satirlar)
    df["Tarih"] = pd.to_datetime(df["Tarih"], errors="coerce")
    for c in ["EvSkor", "DepSkor", "E1", "E2", "E3", "E4", "EUz", "D1", "D2", "D3", "D4", "DUz"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.dropna(subset=["EvSkor", "DepSkor"])
    return df.sort_values("Tarih", ascending=False).reset_index(drop=True)


def takim_adlari(df: pd.DataFrame) -> dict:
    """Kulüp kodu -> en güncel isim (sponsor adı değişse de aynı takım)."""
    ad = {}
    for _, r in df.iterrows():  # tarih sırası yeniden eskiye
        ad.setdefault(r["EvKod"], r["Ev"])
        ad.setdefault(r["DepKod"], r["Dep"])
    return ad


def perspektif(m: pd.DataFrame, kod: str) -> pd.DataFrame:
    """Her maçı 'kod' takımı açısından çevir: A = seçili takım, B = rakip."""
    ev = m["EvKod"] == kod
    o = pd.DataFrame(index=m.index)
    for q in ["1", "2", "3", "4", "Uz"]:
        o["A" + q] = m["E" + q].where(ev, m["D" + q])
        o["B" + q] = m["D" + q].where(ev, m["E" + q])
    o["A"] = m["EvSkor"].where(ev, m["DepSkor"])
    o["B"] = m["DepSkor"].where(ev, m["EvSkor"])
    return o


def seg_hesapla(o: pd.DataFrame) -> dict:
    return {
        "Maç sonu toplam": o["A"] + o["B"],
        "İlk yarı toplam": o["A1"] + o["A2"] + o["B1"] + o["B2"],
        "2. yarı toplam (uzatmasız)": o["A3"] + o["A4"] + o["B3"] + o["B4"],
        "1. çeyrek toplam": o["A1"] + o["B1"],
        "2. çeyrek toplam": o["A2"] + o["B2"],
        "3. çeyrek toplam": o["A3"] + o["B3"],
        "4. çeyrek toplam": o["A4"] + o["B4"],
        "T1 maç sonu sayı": o["A"],
        "T2 maç sonu sayı": o["B"],
        "T1 ilk yarı sayı": o["A1"] + o["A2"],
        "T2 ilk yarı sayı": o["B1"] + o["B2"],
    }


def goster(m: pd.DataFrame, kod: str, ad: str, rakip_ad: str, anahtar: str):
    if m.empty:
        st.info("Bu seçimle maç bulunamadı.")
        return
    o = perspektif(m, kod)
    n = len(m)
    fark = o["A"] - o["B"]
    iy_fark = (o["A1"] + o["A2"]) - (o["B1"] + o["B2"])
    uzatma = (o["AUz"] + o["BUz"]) > 0

    st.markdown(f"**{n} maç** · ort. toplam **{(o['A'] + o['B']).mean():.1f}** · "
                f"ort. ilk yarı **{(o['A1'] + o['A2'] + o['B1'] + o['B2']).mean():.1f}**")
    c1, c2, c3 = st.columns(3)
    c1.metric(f"{ad[:14]} kazandı", f"%{100 * (fark > 0).mean():.0f}")
    c2.metric(f"{rakip_ad[:14]} kazandı", f"%{100 * (fark < 0).mean():.0f}")
    c3.metric("Uzatmaya gitti", f"%{100 * uzatma.mean():.0f}")

    c1, c2, c3 = st.columns(3)
    c1.metric(f"İY {ad[:12]} önde", f"%{100 * (iy_fark > 0).mean():.0f}")
    c2.metric("İY berabere", f"%{100 * (iy_fark == 0).mean():.0f}")
    c3.metric(f"İY {rakip_ad[:12]} önde", f"%{100 * (iy_fark < 0).mean():.0f}")

    seg = seg_hesapla(o)
    st.markdown("##### 🎯 Barem kontrolü")
    st.caption("Barem kutusuna iddiadaki çizgiyi yaz (ör. 159.5), kaç maçta üst çıktığını görürsün. "
               "T1 = " + ad + ", T2 = " + rakip_ad)
    secim = st.selectbox("Neye bakalım", list(seg.keys()), key=f"{anahtar}_seg")
    seri = seg[secim].dropna()
    if seri.empty:
        st.info("Bu maçlarda çeyrek verisi yok.")
    else:
        varsayilan = float(round(seri.median())) + 0.5
        barem = st.number_input("Barem", value=varsayilan, step=1.0, format="%.1f",
                                key=f"{anahtar}_barem_{secim}")
        ust = int((seri > barem).sum())
        c1, c2, c3 = st.columns(3)
        c1.metric("ÜST", f"%{100 * ust / len(seri):.0f}", f"{ust}/{len(seri)} maç", delta_color="off")
        c2.metric("ALT", f"%{100 * (len(seri) - ust) / len(seri):.0f}", f"{len(seri) - ust}/{len(seri)} maç",
                  delta_color="off")
        c3.metric("Ortalama", f"{seri.mean():.1f}", f"min {int(seri.min())} · max {int(seri.max())}",
                  delta_color="off")

    with st.expander("Tüm baremler tek tabloda (ortalama çizgisinde üst %)"):
        rows = []
        for isim, s in seg.items():
            s = s.dropna()
            if s.empty:
                continue
            b = float(round(s.median())) + 0.5
            rows.append((isim, f"{s.mean():.1f}", f"{int(s.min())}-{int(s.max())}", b,
                         f"%{100 * (s > b).mean():.0f}"))
        st.dataframe(pd.DataFrame(rows, columns=["", "Ort.", "Min-Max", "Barem", "Üst"]),
                     hide_index=True, width="stretch")

    with st.expander("Fark (handikap)"):
        st.write(f"Ortalama fark ({ad} açısından): **{fark.mean():+.1f}**")
        for h in [-10.5, -5.5, -2.5, 2.5, 5.5, 10.5]:
            st.write(f"{ad} {h:+.1f} handikapla kazanır: %{100 * ((fark + h) > 0).mean():.0f}")

    with st.expander("Maç listesi", expanded=(anahtar == "h2h")):
        liste = pd.DataFrame({
            "Tarih": m["Tarih"].dt.strftime("%d.%m.%Y"),
            "Kupa": m["Kupa"],
            "Ev": m["Ev"],
            "Skor": m["EvSkor"].astype(int).astype(str) + "-" + m["DepSkor"].astype(int).astype(str),
            "İY": (m["E1"] + m["E2"]).astype("Int64").astype(str) + "-" + (m["D1"] + m["D2"]).astype("Int64").astype(str),
            "Çeyrekler": [f"{a}-{b} / {c}-{d} / {e}-{f} / {g}-{h}" for a, b, c, d, e, f, g, h in zip(
                m["E1"].astype("Int64"), m["D1"].astype("Int64"), m["E2"].astype("Int64"), m["D2"].astype("Int64"),
                m["E3"].astype("Int64"), m["D3"].astype("Int64"), m["E4"].astype("Int64"), m["D4"].astype("Int64"))],
            "Dep": m["Dep"],
        })
        st.dataframe(liste, hide_index=True, width="stretch")


def guvenli_barem(seri: pd.Series, esik=0.75):
    """%esik ihtimalle tutan en yüksek ÜST baremi ve en düşük ALT baremi."""
    seri = seri.dropna()
    if len(seri) < 4:
        return None, None
    ust = alt = None
    for b in [x + 0.5 for x in range(int(seri.min()) - 1, int(seri.max()) + 1)]:
        if (seri > b).mean() >= esik:
            ust = (b, (seri > b).mean())
        if alt is None and (seri < b).mean() >= esik:
            alt = (b, (seri < b).mean())
    return ust, alt


def en_belirgin(m: pd.DataFrame, kod: str, ad: str, rakip: str):
    n = len(m)
    st.markdown("### 🎯 Bu maçta en belirgin")
    if n == 0:
        st.warning("Aralarında maç bulunamadı. Form sekmelerine bak.")
        return
    if n < 4:
        st.warning(f"Aralarında sadece {n} maç var, yorum için az. Form sekmelerine de bak.")
    o = perspektif(m, kod)
    fark = o["A"] - o["B"]
    iy_fark = (o["A1"] + o["A2"]) - (o["B1"] + o["B2"])
    adaylar = []
    k = (fark > 0).mean()
    adaylar.append((f"MS {ad} kazanır" if k >= 0.5 else f"MS {rakip} kazanır", max(k, 1 - k)))
    k = (iy_fark > 0).mean()
    adaylar.append((f"İY {ad} önde" if k >= 0.5 else f"İY {rakip} önde", max(k, 1 - (iy_fark >= 0).mean())))
    seg = seg_hesapla(o)
    for isim in ["Maç sonu toplam", "İlk yarı toplam", "T1 ilk yarı sayı", "T2 ilk yarı sayı"]:
        etiket = isim.replace("T1", ad).replace("T2", rakip)
        ust, alt = guvenli_barem(seg[isim])
        if ust:
            adaylar.append((f"{etiket} {ust[0]:.1f} ÜST", ust[1]))
        if alt:
            adaylar.append((f"{etiket} {alt[0]:.1f} ALT", alt[1]))
    adaylar.sort(key=lambda t: t[1], reverse=True)
    st.caption(f"Aralarındaki {n} maça göre. Baremler, maçların en az %75'inde tutan çizgiler.")
    for i, (isim, oran) in enumerate(adaylar[:5]):
        if i == 0:
            st.success(f"**{isim}** — %{100 * oran:.0f}")
        else:
            st.write(f"{i + 1}. **{isim}** — %{100 * oran:.0f}")
    st.divider()


def basketbol_sayfasi():
    st.caption("EuroLeague + EuroCup · son 16 sezon · çeyrek skorları dahil · kaynak: EuroLeague resmi verisi")

    kupalar = st.multiselect("Turnuvalar", list(KUPALAR.values()), default=list(KUPALAR.values()))
    kodlar = tuple(k for k, v in KUPALAR.items() if v in kupalar)
    if not kodlar:
        st.warning("En az bir turnuva seç.")
        st.stop()

    with st.spinner("Basketbol verileri indiriliyor (ilk açılışta 20-40 sn sürebilir)…"):
        df = tum_veri(kodlar)
    if df.empty:
        st.error("Veri indirilemedi. Biraz sonra tekrar dene.")
        st.stop()

    adlar = takim_adlari(df)
    sirali = sorted(adlar, key=lambda k: adlar[k])
    etiket = {k: adlar[k] for k in sirali}

    def idx(kod):
        return sirali.index(kod) if kod in sirali else 0

    c1, c2 = st.columns(2)
    a = c1.selectbox("Takım 1", sirali, index=idx("ULK"), format_func=etiket.get, key="b_t1")
    b = c2.selectbox("Takım 2", sirali, index=idx("GAL") if "GAL" in sirali else idx("IST"),
                     format_func=etiket.get, key="b_t2")

    with st.expander("Filtreler"):
        sezonlar = sorted(df["Sezon"].unique(), reverse=True)
        kac = st.slider("Kaç sezon geriye gidilsin", 1, len(sezonlar), len(sezonlar), key="b_sezon")
        saha = st.radio("Saha", ["Hepsi", "Sadece Takım 1 evinde", "Sadece Takım 2 evinde"],
                        horizontal=True, key="b_saha")
        form_n = st.slider("Form için son kaç maç", 5, 40, 10, key="b_form")

    if a == b:
        st.warning("İki farklı takım seç.")
        st.stop()

    d = df[df["Sezon"].isin(sezonlar[:kac])]
    h2h = d[((d["EvKod"] == a) & (d["DepKod"] == b)) | ((d["EvKod"] == b) & (d["DepKod"] == a))]
    if saha.startswith("Sadece Takım 1"):
        h2h = h2h[h2h["EvKod"] == a]
    elif saha.startswith("Sadece Takım 2"):
        h2h = h2h[h2h["EvKod"] == b]

    ad_a, ad_b = etiket[a], etiket[b]
    en_belirgin(h2h, a, ad_a, ad_b)
    s1, s2, s3 = st.tabs(["🤝 Tüm yüzdeler", "📈 Takım 1 formu", "📈 Takım 2 formu"])
    with s1:
        st.markdown(f"### {ad_a} – {ad_b}")
        goster(h2h, a, ad_a, ad_b, "h2h")
    with s2:
        fa = d[(d["EvKod"] == a) | (d["DepKod"] == a)].head(form_n)
        st.markdown(f"### {ad_a} · son {len(fa)} maç")
        goster(fa, a, ad_a, "Rakip", "fa")
    with s3:
        fb = d[(d["EvKod"] == b) | (d["DepKod"] == b)].head(form_n)
        st.markdown(f"### {ad_b} · son {len(fb)} maç")
        goster(fb, b, ad_b, "Rakip", "fb")

    st.caption("⚠️ Geçmiş istatistiktir, garanti değildir. Türkiye Basketbol Süper Ligi maçları henüz dahil değil; "
               "sadece EuroLeague/EuroCup maçları. Maç sonu toplamına uzatma dahildir.")
