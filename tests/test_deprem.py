import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

import deprem
from deprem import (TSI, KaynakHatasi, afad_ayristir, bolge_bul, depremleri_al, filtrele,
                    kandilli_ayristir, mesafe_km)
from deprem import __main__ as cli
from deprem import bildirim

ORNEK = Path(__file__).parent / "ornekler"
KANDILLI = (ORNEK / "kandilli_lst0.asp.html").read_bytes()
AFAD = (ORNEK / "afad_event_filter.json").read_bytes()


# ---------------------------------------------------------------- ayrıştırma

def test_kandilli_ayristir():
    liste = kandilli_ayristir(KANDILLI)
    assert len(liste) == 19
    d = liste[0]
    assert d.zaman == datetime(2026, 12, 8, 19, 51, 41, tzinfo=TSI)  # Kandilli saatleri TSİ
    assert (d.enlem, d.boylam, d.derinlik_km) == (38.9398, 26.7455, 5.4)
    assert d.buyukluk == 1.8 and d.buyukluk_turu == "ML"
    assert d.yer == "DENIZKOY-DIKILI (IZMIR)" and d.il == "İzmir"
    assert d.cozum == "İlksel" and d.kaynak == "Kandilli"


def test_kandilli_revize_ve_coklu_buyukluk():
    liste = kandilli_ayristir(KANDILLI)
    revize = [d for d in liste if d.cozum and d.cozum.startswith("REVIZE")]
    assert len(revize) == 1 and revize[0].cozum == "REVIZE01 (2026.12.04 12:26:09)"
    buyuk = next(d for d in liste if d.buyukluk == 5.6)
    assert buyuk.buyuklukler == {"ML": 5.6, "Mw": 5.5}


def test_kandilli_utf8_ve_1254_ayni():
    metin = KANDILLI.decode("windows-1254")
    assert kandilli_ayristir(metin.encode("utf-8")) == kandilli_ayristir(KANDILLI)


def test_kandilli_bozuk_sayfa():
    with pytest.raises(KaynakHatasi):
        kandilli_ayristir(b"<html>bakim</html>")


def test_afad_ayristir_utc_tsiye_cevrilir():
    liste = afad_ayristir(AFAD)
    d = liste[0]
    assert d.zaman == datetime(2026, 12, 8, 19, 36, 29, tzinfo=TSI)  # AFAD 16:36:29 UTC
    assert d.buyukluk == 2.6 and d.buyukluk_turu == "ML"
    assert d.il == "Van" and d.kaynak == "AFAD"


def test_afad_bozuk_json():
    with pytest.raises(KaynakHatasi):
        afad_ayristir(b"<html>502</html>")
    assert afad_ayristir(b"[]") == []


# ---------------------------------------------------------------- kaynak / yedek

@pytest.fixture
def kaynaklar(monkeypatch):
    durum = {"kandilli": KANDILLI, "afad": AFAD, "istekler": []}

    def indir(url, zaman_asimi=20):
        ad = "kandilli" if "koeri" in url else "afad"
        durum["istekler"].append(url)
        v = durum[ad]
        if isinstance(v, Exception):
            raise v
        return v
    monkeypatch.setattr(deprem, "_indir", indir)
    return durum


def test_otomatik_kandilli_dusunce_afada_gecer(kaynaklar):
    kaynaklar["kandilli"] = KaynakHatasi("HTTP 500")
    liste, kaynak, uyarilar = depremleri_al()
    assert kaynak == "AFAD" and liste
    assert uyarilar == ["Kandilli kaynağına ulaşılamadı: HTTP 500"]


def test_otomatik_once_kandilli(kaynaklar):
    _, kaynak, uyarilar = depremleri_al()
    assert kaynak == "Kandilli" and uyarilar == []


def test_iki_kaynak_da_cokmusse(kaynaklar):
    kaynaklar["kandilli"] = KaynakHatasi("HTTP 500")
    kaynaklar["afad"] = KaynakHatasi("timed out")
    with pytest.raises(KaynakHatasi) as e:
        depremleri_al()
    assert "Kandilli" in str(e.value) and "AFAD" in str(e.value)


def test_kaynak_secilirse_yedek_yok(kaynaklar):
    kaynaklar["kandilli"] = KaynakHatasi("HTTP 500")
    with pytest.raises(KaynakHatasi):
        depremleri_al("kandilli")


def test_afad_tarih_utc_gonderilir(kaynaklar):
    depremleri_al("afad", datetime(2026, 12, 1, 3, 0, tzinfo=TSI), datetime(2026, 12, 3, tzinfo=TSI))
    url = kaynaklar["istekler"][-1]
    assert "start=2026-12-01T00%3A00%3A00" in url and "end=2026-12-02T21%3A00%3A00" in url


# ---------------------------------------------------------------- filtreler

def test_min_buyukluk():
    liste = kandilli_ayristir(KANDILLI)
    assert [d.buyukluk for d in filtrele(liste, min_buyukluk=4)] == [4.2, 5.6]


def test_il_turkce_duyarsiz():
    k = kandilli_ayristir(KANDILLI)
    a = afad_ayristir(AFAD)
    assert len(filtrele(k, il="izmir")) == len(filtrele(k, il="İZMİR")) == 1
    assert {d.il for d in filtrele(a, il="van")} == {"Van"}
    assert len(filtrele(a, il="van")) == 5
    assert filtrele(k, il="corum")[0].il == "Çorum"


def test_bolge():
    k = kandilli_ayristir(KANDILLI)
    ege = filtrele(k, bolge="ege")
    assert {d.il for d in ege} == {"İzmir", "Ege Denizi", "Muğla"}
    assert bolge_bul("Çorum") == "Karadeniz"
    with pytest.raises(ValueError):
        filtrele(k, bolge="uzay")


def test_mesafe_ve_konum():
    assert mesafe_km(41.0082, 28.9784, 39.9334, 32.8597) == pytest.approx(350, abs=5)  # İstanbul-Ankara
    a = afad_ayristir(AFAD)
    yakin = filtrele(a, konum=(38.5, 43.4), km=60)  # Van
    assert yakin and all(d.uzaklik_km <= 60 for d in yakin)
    assert all(d.uzaklik_km is not None for d in filtrele(a, konum=(38.5, 43.4)))


def test_zaman_penceresi_ve_siralama():
    k = kandilli_ayristir(KANDILLI)
    bas = datetime(2026, 12, 8, 17, 0, tzinfo=TSI)
    s = filtrele(k, baslangic=bas)
    assert all(d.zaman >= bas for d in s)
    assert [d.zaman for d in s] == sorted((d.zaman for d in s), reverse=True)
    bit = datetime(2026, 12, 5, tzinfo=TSI)
    assert all(d.zaman <= bit for d in filtrele(k, bitis=bit))


# ---------------------------------------------------------------- komut satırı

def test_cli_tablo(kaynaklar, capsys):
    assert cli.main(["-n", "3", "--renk", "asla"]) == 0
    out = capsys.readouterr().out
    assert "Tarih (TSİ)" in out and "DENIZKOY-DIKILI (IZMIR)" in out
    assert "3 deprem · kaynak: Kandilli" in out


def test_cli_json(kaynaklar, capsys):
    assert cli.main(["--json", "-n", "2", "--min", "2"]) == 0
    veri = json.loads(capsys.readouterr().out)
    assert veri["kaynak"] == "Kandilli" and veri["adet"] == 2
    assert veri["depremler"][0]["zaman"].endswith("+03:00")


def test_cli_yedek_uyarisi(kaynaklar, capsys):
    kaynaklar["kandilli"] = KaynakHatasi("HTTP 500")
    assert cli.main(["--renk", "asla"]) == 0
    cap = capsys.readouterr()
    assert "uyarı: Kandilli kaynağına ulaşılamadı" in cap.err and "AFAD" in cap.out


def test_cli_hepsi_cokmus(kaynaklar, capsys):
    kaynaklar["kandilli"] = KaynakHatasi("HTTP 500")
    kaynaklar["afad"] = KaynakHatasi("HTTP 503")
    assert cli.main([]) == 1
    assert "deprem verisi alınamadı" in capsys.readouterr().err


def test_cli_km_konumsuz(kaynaklar):
    with pytest.raises(SystemExit):
        cli.main(["--km", "50"])


def test_cli_turkce_ondalik_ve_konum(kaynaklar, capsys):
    assert cli.main(["--konum", "38.4,27.1", "--json", "-n", "0"]) == 0
    veri = json.loads(capsys.readouterr().out)
    assert "uzaklik_km" in veri["depremler"][0]
    assert cli.main(["--min", "1,5", "--json", "-n", "0"]) == 0
    veri = json.loads(capsys.readouterr().out)
    assert all(d["buyukluk"] >= 1.5 for d in veri["depremler"])


# ---------------------------------------------------------------- izleme

def test_izle_yeni_depremi_bildirir(kaynaklar, monkeypatch, capsys):
    gonderilen = []
    monkeypatch.setattr(bildirim, "gonder", lambda d, **kw: gonderilen.append(d) or [])
    turlar = []

    def uyku(s):
        turlar.append(s)
        # 2. turdan önce Kandilli listesinin başına yeni, büyük bir deprem ekle
        if len(turlar) == 1:
            metin = KANDILLI.decode("windows-1254")
            yeni = ("2026.12.08 20:30:00  38.5000   39.5000        7.0      -.-  4.7  4.6   "
                    "YENI-DEPREM (ELAZIG)                                 İlksel\r\n")
            i = metin.index("2026.12.08 19:51:41")
            kaynaklar["kandilli"] = (metin[:i] + yeni + metin[i:]).encode("windows-1254")
    a = cli._ayristirici().parse_args(["--izle", "--min", "4", "--aralik", "30", "--renk", "asla"])
    assert cli.izle(a, uyku=uyku, tur_siniri=3) == 0
    assert [d.yer for d in gonderilen] == ["YENI-DEPREM (ELAZIG)"]
    assert turlar == [30, 30]
    assert "başlangıç" in capsys.readouterr().out


def test_izle_kaynak_degisince_tekrar_bildirmez(kaynaklar, monkeypatch, capsys):
    gonderilen = []
    monkeypatch.setattr(bildirim, "gonder", lambda d, **kw: gonderilen.append(d) or [])
    sayac = []

    def uyku(s):
        sayac.append(s)
        kaynaklar["kandilli"] = KaynakHatasi("HTTP 500")  # ilk turdan sonra Kandilli düşer
    a = cli._ayristirici().parse_args(["--izle", "--aralik", "20"])
    cli.izle(a, uyku=uyku, tur_siniri=3)
    assert gonderilen == []
    assert "kaynak Kandilli -> AFAD değişti" in capsys.readouterr().err


def test_bildirim_mesaji_ve_webhook(monkeypatch):
    d = afad_ayristir(AFAD)[0]
    m = bildirim.mesaj(d)
    assert "2.6 ML" in m and "Tuşba (Van)" in m and "19:36:29 TSİ" in m
    istekler = []

    def sahte_post(url, veri, tur):
        istekler.append((url, veri, tur))
    monkeypatch.setattr(bildirim, "_post", sahte_post)
    monkeypatch.setattr(bildirim, "masaustu", lambda b, g: True)
    assert bildirim.gonder(d, discord_webhook="https://discord.test/hook",
                           telegram_token="TOK", telegram_sohbet="42") == []
    assert json.loads(istekler[0][1])["content"].startswith("Deprem: 2.6 ML")
    assert b"chat_id=42" in istekler[1][1]
