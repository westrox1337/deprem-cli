"""Türkiye'deki son depremler: Kandilli Rasathanesi (lst0.asp) ve AFAD (apiv2/event/filter).

Bağımlılık yok, sadece standart kütüphane (urllib).

    from deprem import depremleri_al, filtrele

    liste, kaynak, uyarilar = depremleri_al()
    for d in filtrele(liste, min_buyukluk=3):
        print(d.zaman, d.buyukluk, d.yer)
"""
from __future__ import annotations

import json
import math
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from typing import Iterable

__all__ = [
    "Deprem", "KaynakHatasi", "TSI", "KANDILLI_URL", "AFAD_URL",
    "kandilli_ayristir", "afad_ayristir", "kandilli_al", "afad_al", "depremleri_al",
    "filtrele", "mesafe_km", "iller", "bolge_bul", "anahtar", "turkce_saat",
]
__version__ = "0.1.0"

TSI = timezone(timedelta(hours=3), "TSİ")  # Türkiye 2016'dan beri yıl boyu UTC+3
_UTC = timezone.utc

KANDILLI_URL = "http://www.koeri.boun.edu.tr/scripts/lst0.asp"
# deprem.afad.gov.tr bu adrese yönlendiriyor; doğrudan gitmek bir yönlendirmeyi atlar.
AFAD_URL = "https://servisnet.afad.gov.tr/apigateway/deprem/apiv2/event/filter"


class KaynakHatasi(Exception):
    """Bir deprem kaynağına ulaşılamadı ya da yanıtı okunamadı."""


@dataclass(frozen=True)
class Deprem:
    zaman: datetime                 # Türkiye saati (TSİ, UTC+3), aware
    enlem: float
    boylam: float
    derinlik_km: float | None
    buyukluk: float | None          # gösterilen büyüklük: Kandilli'de ML > Mw > MD, AFAD'da verilen
    buyukluk_turu: str              # "ML", "Mw", "MD" ...
    yer: str
    kaynak: str                     # "Kandilli" | "AFAD"
    il: str | None = None           # il (ya da deniz/ülke) adı, Türkçe yazımıyla
    cozum: str | None = None        # Kandilli: "İlksel", "REVIZE01" ...
    buyuklukler: dict[str, float] = field(default_factory=dict)  # Kandilli: {"ML": 5.6, "Mw": 5.5}
    uzaklik_km: float | None = None  # --konum verildiyse o noktaya uzaklık

    @property
    def kimlik(self) -> str:
        """İzleme modunda aynı depremi bir kez bildirmek için anahtar (aynı kaynak içinde)."""
        return f"{self.kaynak}|{self.zaman:%Y%m%d%H%M%S}|{self.enlem:.3f}|{self.boylam:.3f}"

    def sozluk(self) -> dict:
        d = {
            "zaman": self.zaman.isoformat(timespec="seconds"),
            "buyukluk": self.buyukluk,
            "buyukluk_turu": self.buyukluk_turu,
            "derinlik_km": self.derinlik_km,
            "enlem": self.enlem,
            "boylam": self.boylam,
            "yer": self.yer,
            "il": self.il,
            "kaynak": self.kaynak,
        }
        if self.buyuklukler:
            d["buyuklukler"] = dict(self.buyuklukler)
        if self.cozum:
            d["cozum"] = self.cozum
        if self.uzaklik_km is not None:
            d["uzaklik_km"] = round(self.uzaklik_km, 1)
        return d


# ---------------------------------------------------------------- Türkçe metin

_ASCII = str.maketrans("çğıöşüÇĞİIÖŞÜâîû", "cgiosuCGIIOSUaiu")


def anahtar(metin: str) -> str:
    """Karşılaştırma için sadeleştirir: "İzmir", "IZMIR", "izmir" -> "izmir"; "Çorum" -> "corum"."""
    s = metin.replace("İ", "i").replace("I", "i").replace("ı", "i").lower()
    return s.translate(_ASCII).strip()


# 81 il, plaka sırasıyla
_IL_ADLARI = [
    "Adana", "Adıyaman", "Afyonkarahisar", "Ağrı", "Amasya", "Ankara", "Antalya", "Artvin", "Aydın",
    "Balıkesir", "Bilecik", "Bingöl", "Bitlis", "Bolu", "Burdur", "Bursa", "Çanakkale", "Çankırı",
    "Çorum", "Denizli", "Diyarbakır", "Edirne", "Elazığ", "Erzincan", "Erzurum", "Eskişehir",
    "Gaziantep", "Giresun", "Gümüşhane", "Hakkari", "Hatay", "Isparta", "Mersin", "İstanbul", "İzmir",
    "Kars", "Kastamonu", "Kayseri", "Kırklareli", "Kırşehir", "Kocaeli", "Konya", "Kütahya", "Malatya",
    "Manisa", "Kahramanmaraş", "Mardin", "Muğla", "Muş", "Nevşehir", "Niğde", "Ordu", "Rize", "Sakarya",
    "Samsun", "Siirt", "Sinop", "Sivas", "Tekirdağ", "Tokat", "Trabzon", "Tunceli", "Şanlıurfa", "Uşak",
    "Van", "Yozgat", "Zonguldak", "Aksaray", "Bayburt", "Karaman", "Kırıkkale", "Batman", "Şırnak",
    "Bartın", "Ardahan", "Iğdır", "Yalova", "Karabük", "Kilis", "Osmaniye", "Düzce",
]
_IL = {anahtar(a): a for a in _IL_ADLARI}

_BOLGELER = {
    "Marmara": ["Balıkesir", "Bilecik", "Bursa", "Çanakkale", "Edirne", "İstanbul", "Kırklareli",
                "Kocaeli", "Sakarya", "Tekirdağ", "Yalova", "Marmara Denizi"],
    "Ege": ["Afyonkarahisar", "Aydın", "Denizli", "İzmir", "Kütahya", "Manisa", "Muğla", "Uşak",
            "Ege Denizi"],
    "Akdeniz": ["Adana", "Antalya", "Burdur", "Hatay", "Isparta", "Kahramanmaraş", "Mersin",
                "Osmaniye", "Akdeniz"],
    "İç Anadolu": ["Aksaray", "Ankara", "Çankırı", "Eskişehir", "Karaman", "Kayseri", "Kırıkkale",
                   "Kırşehir", "Konya", "Nevşehir", "Niğde", "Sivas", "Yozgat"],
    "Karadeniz": ["Amasya", "Artvin", "Bartın", "Bayburt", "Bolu", "Çorum", "Düzce", "Giresun",
                  "Gümüşhane", "Karabük", "Kastamonu", "Ordu", "Rize", "Samsun", "Sinop", "Tokat",
                  "Trabzon", "Zonguldak", "Karadeniz"],
    "Doğu Anadolu": ["Ağrı", "Ardahan", "Bingöl", "Bitlis", "Elazığ", "Erzincan", "Erzurum", "Hakkari",
                     "Iğdır", "Kars", "Malatya", "Muş", "Tunceli", "Van"],
    "Güneydoğu Anadolu": ["Adıyaman", "Batman", "Diyarbakır", "Gaziantep", "Kilis", "Mardin", "Siirt",
                          "Şanlıurfa", "Şırnak"],
}
_YER_ADLARI = {anahtar(a): a for a in [
    "Ege Denizi", "Marmara Denizi", "Akdeniz", "Karadeniz", "Yunanistan", "Bulgaristan", "Suriye",
    "İran", "Irak", "Gürcistan", "Ermenistan", "Kıbrıs", "Türkiye-İran Sınır Bölgesi",
    "Türkiye-Irak Sınır Bölgesi", "Türkiye-Suriye Sınır Bölgesi", "Türkiye-Gürcistan Sınır Bölgesi",
    "Türkiye-Ermenistan Sınır Bölgesi",
]}
_YER_ADLARI.update({k.replace("turkiye", "turkey"): v for k, v in list(_YER_ADLARI.items())})

_IL_BOLGE = {anahtar(il): bolge for bolge, iller_ in _BOLGELER.items() for il in iller_}
_BOLGE = {anahtar(b): b for b in _BOLGELER}
_BOLGE["icanadolu"] = "İç Anadolu"
_BOLGE["guneydogu"] = "Güneydoğu Anadolu"
_BOLGE["dogu"] = "Doğu Anadolu"


def iller() -> list[str]:
    """81 ilin adı (plaka sırasıyla)."""
    return list(_IL_ADLARI)


def bolge_bul(il: str | None) -> str | None:
    """İlin (ya da denizin) coğrafi bölgesi: "Van" -> "Doğu Anadolu"."""
    return _IL_BOLGE.get(anahtar(il)) if il else None


def _il_adi(ham: str | None) -> str | None:
    if not ham:
        return None
    return _IL.get(anahtar(ham), ham.strip())


# ---------------------------------------------------------------- Kandilli

_KANDILLI_SATIR = re.compile(
    r"^(\d{4}\.\d{2}\.\d{2}) (\d{2}:\d{2}:\d{2})\s+"
    r"(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s+"
    r"(\S+)\s+(\S+)\s+(\S+)\s+(.*\S)\s*$"
)


def _kandilli_sayi(s: str) -> float | None:
    try:
        return float(s)
    except ValueError:  # "-.-" : bu büyüklük türü verilmemiş
        return None


def _kandilli_coz(veri: bytes) -> str:
    for kodlama in ("utf-8", "windows-1254"):
        try:
            return veri.decode(kodlama)
        except UnicodeDecodeError:
            continue
    return veri.decode("windows-1254", errors="replace")


def _kandilli_il(yer: str) -> str | None:
    """'DENIZKOY-DIKILI (IZMIR)' -> 'İzmir'; 'EGE DENIZI' -> 'Ege Denizi'; 'YUNANISTAN' -> 'Yunanistan'."""
    parantez = re.findall(r"\(([^()]*)\)", yer)
    ham = parantez[-1] if parantez else yer
    ad = _IL.get(anahtar(ham)) or _YER_ADLARI.get(anahtar(ham))
    if ad:
        return ad
    return " ".join(k[:1].upper() + k[1:].lower() for k in ham.split())


def kandilli_ayristir(veri: bytes) -> list[Deprem]:
    """Kandilli lst0.asp sayfasını (HTML içindeki sabit genişlikli liste) okur."""
    metin = _kandilli_coz(veri)
    sonuc: list[Deprem] = []
    for satir in metin.splitlines():
        m = _KANDILLI_SATIR.match(satir.strip("\r"))
        if not m:
            continue
        tarih, saat, enlem, boylam, derinlik, md, ml, mw, kalan = m.groups()
        # kalan = "YER ...   Çözüm Niteliği" (İlksel / REVIZE01   (tarih)); yer ile çözüm arasında >=2 boşluk
        parcalar = re.split(r"\s{2,}", kalan, maxsplit=1)
        yer = parcalar[0].strip()
        cozum = " ".join(parcalar[1].split()) if len(parcalar) > 1 else None
        buyuklukler = {t: v for t, s in (("MD", md), ("ML", ml), ("Mw", mw))
                       if (v := _kandilli_sayi(s)) is not None}
        tur = next((t for t in ("ML", "Mw", "MD") if t in buyuklukler), "ML")
        try:
            zaman = datetime.strptime(f"{tarih} {saat}", "%Y.%m.%d %H:%M:%S").replace(tzinfo=TSI)
        except ValueError:
            continue
        sonuc.append(Deprem(
            zaman=zaman, enlem=float(enlem), boylam=float(boylam), derinlik_km=float(derinlik),
            buyukluk=buyuklukler.get(tur), buyukluk_turu=tur, yer=yer, kaynak="Kandilli",
            il=_kandilli_il(yer), cozum=cozum, buyuklukler=buyuklukler,
        ))
    if not sonuc:
        raise KaynakHatasi("Kandilli sayfasında deprem satırı bulunamadı (sayfa biçimi değişmiş olabilir)")
    return sonuc


# ---------------------------------------------------------------- AFAD

def _afad_sayi(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def afad_ayristir(veri: bytes) -> list[Deprem]:
    """AFAD apiv2/event/filter JSON yanıtını okur. AFAD saatleri UTC'dir, TSİ'ye çevrilir."""
    try:
        kayitlar = json.loads(veri.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise KaynakHatasi(f"AFAD yanıtı JSON değil: {e}") from e
    if not isinstance(kayitlar, list):
        raise KaynakHatasi("AFAD yanıtı beklenen liste biçiminde değil")
    sonuc = []
    for k in kayitlar:
        if not isinstance(k, dict):
            continue
        try:
            zaman = datetime.fromisoformat(str(k["date"])).replace(tzinfo=_UTC).astimezone(TSI)
            enlem, boylam = float(k["latitude"]), float(k["longitude"])
        except (KeyError, ValueError, TypeError):
            continue
        tur = (k.get("type") or "ML").strip()
        il = _il_adi(k.get("province"))
        ulke = k.get("country")
        if ulke and anahtar(ulke) != "turkiye" and il is None:
            il = ulke
        sonuc.append(Deprem(
            zaman=zaman, enlem=enlem, boylam=boylam, derinlik_km=_afad_sayi(k.get("depth")),
            buyukluk=_afad_sayi(k.get("magnitude")), buyukluk_turu=tur,
            yer=(k.get("location") or "").strip(), kaynak="AFAD", il=il,
        ))
    return sonuc


# ---------------------------------------------------------------- indirme

def _indir(url: str, zaman_asimi: float = 20) -> bytes:
    istek = urllib.request.Request(url, headers={"User-Agent": f"deprem-cli/{__version__}"})
    try:
        with urllib.request.urlopen(istek, timeout=zaman_asimi) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        raise KaynakHatasi(f"HTTP {e.code}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise KaynakHatasi(str(getattr(e, "reason", e))) from e


def kandilli_al() -> list[Deprem]:
    return kandilli_ayristir(_indir(KANDILLI_URL))


def afad_al(baslangic: datetime | None = None, bitis: datetime | None = None,
            limit: int = 500) -> list[Deprem]:
    """AFAD'dan çeker. baslangic/bitis verilirse AFAD'a UTC olarak gönderilir (eski kayıtlar için)."""
    q: dict[str, str] = {"limit": str(limit), "orderby": "timedesc"}
    if baslangic is not None:
        q["start"] = baslangic.astimezone(_UTC).strftime("%Y-%m-%dT%H:%M:%S")
    if bitis is not None:
        q["end"] = bitis.astimezone(_UTC).strftime("%Y-%m-%dT%H:%M:%S")
    return afad_ayristir(_indir(AFAD_URL + "?" + urllib.parse.urlencode(q)))


def depremleri_al(kaynak: str = "otomatik", baslangic: datetime | None = None,
                  bitis: datetime | None = None) -> tuple[list[Deprem], str, list[str]]:
    """Depremleri çeker: (liste, kullanılan kaynak, uyarılar).

    kaynak="otomatik": önce Kandilli, olmazsa AFAD. "kandilli"/"afad": sadece o kaynak.
    """
    kaynak = anahtar(kaynak)
    if kaynak == "kandilli":
        sira = ["Kandilli"]
    elif kaynak == "afad":
        sira = ["AFAD"]
    elif kaynak == "otomatik":
        sira = ["Kandilli", "AFAD"]
    else:
        raise ValueError(f"bilinmeyen kaynak: {kaynak} (otomatik, kandilli, afad)")
    uyarilar = []
    for ad in sira:
        try:
            if ad == "Kandilli":
                liste = kandilli_al()
            else:
                liste = afad_al(baslangic, bitis)
            return liste, ad, uyarilar
        except KaynakHatasi as e:
            uyarilar.append(f"{ad} kaynağına ulaşılamadı: {e}")
    raise KaynakHatasi("; ".join(uyarilar))


# ---------------------------------------------------------------- filtreler

def mesafe_km(enlem1: float, boylam1: float, enlem2: float, boylam2: float) -> float:
    """İki nokta arası kuş uçuşu uzaklık (haversine, km)."""
    r = 6371.0088
    f1, f2 = math.radians(enlem1), math.radians(enlem2)
    df = f2 - f1
    dl = math.radians(boylam2 - boylam1)
    a = math.sin(df / 2) ** 2 + math.cos(f1) * math.cos(f2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _yer_eslesir(d: Deprem, aranan: str) -> bool:
    a = anahtar(aranan)
    return (d.il is not None and anahtar(d.il) == a) or a in anahtar(d.yer)


def filtrele(liste: Iterable[Deprem], *, min_buyukluk: float | None = None, il: str | None = None,
             bolge: str | None = None, konum: tuple[float, float] | None = None,
             km: float | None = None, baslangic: datetime | None = None,
             bitis: datetime | None = None) -> list[Deprem]:
    """Filtreleri uygular, yeniden eskiye sıralar. konum verilirse uzaklik_km doldurulur."""
    if bolge is not None and anahtar(bolge) not in _BOLGE:
        raise ValueError(f"bilinmeyen bölge: {bolge} ({', '.join(_BOLGELER)})")
    sonuc = []
    for d in liste:
        if konum is not None:
            d = replace(d, uzaklik_km=mesafe_km(konum[0], konum[1], d.enlem, d.boylam))
        if min_buyukluk is not None and (d.buyukluk is None or d.buyukluk < min_buyukluk):
            continue
        if il is not None and not _yer_eslesir(d, il):
            continue
        if bolge is not None:
            hedef = _BOLGE[anahtar(bolge)]
            if bolge_bul(d.il) != hedef and anahtar(hedef) not in anahtar(d.yer):
                continue
        if km is not None and konum is not None and (d.uzaklik_km is None or d.uzaklik_km > km):
            continue
        if baslangic is not None and d.zaman < baslangic:
            continue
        if bitis is not None and d.zaman > bitis:
            continue
        sonuc.append(d)
    sonuc.sort(key=lambda d: d.zaman, reverse=True)
    return sonuc


def turkce_saat(z: datetime) -> str:
    return z.astimezone(TSI).strftime("%d.%m.%Y %H:%M:%S")
