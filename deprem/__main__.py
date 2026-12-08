"""Komut satırı:
  deprem                              son depremler
  deprem --min 3 --il izmir           İzmir'de 3 ve üstü
  deprem --konum 41.01,28.98 --km 150 İstanbul'a 150 km içindeki depremler
  deprem --saat 24 --json             son 24 saat, JSON
  deprem --izle --min 4               yeni 4+ deprem olunca bildirim
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta

from deprem import (TSI, Deprem, KaynakHatasi, __version__, depremleri_al, filtrele)
from deprem import bildirim

_RENK = {"kirmizi": "\033[1;31m", "sari": "\033[33m", "yesil": "\033[32m", "soluk": "\033[2m",
         "kalin": "\033[1m", "sifir": "\033[0m"}


def _sayi(s: str) -> float:
    """'3.5' ve Türkçe '3,5' kabul eder."""
    try:
        return float(s.replace(",", "."))
    except ValueError:
        raise argparse.ArgumentTypeError(f"sayı değil: {s}")


def _konum(s: str) -> tuple[float, float]:
    try:
        enlem, boylam = (float(p.strip().replace(",", ".")) for p in s.split(",")) \
            if s.count(",") == 1 else (float(p) for p in s.split())
    except ValueError:
        raise argparse.ArgumentTypeError(f"konum 'enlem,boylam' olmalı: {s}")
    if not (-90 <= enlem <= 90 and -180 <= boylam <= 180):
        raise argparse.ArgumentTypeError(f"konum aralık dışı: {s}")
    return enlem, boylam


def _zaman(s: str) -> datetime:
    """'2026-12-08', '2026-12-08 15:30', '2026-12-08T15:30' (Türkiye saati) ya da saat dilimli ISO."""
    try:
        z = datetime.fromisoformat(s.strip())
    except ValueError:
        raise argparse.ArgumentTypeError(f"tarih anlaşılamadı: {s} (örn. 2026-12-08 ya da '2026-12-08 15:30')")
    return z if z.tzinfo else z.replace(tzinfo=TSI)


def _renkli_mi(secim: str) -> bool:
    if secim == "her-zaman":
        return True
    if secim == "asla" or os.environ.get("NO_COLOR") or not sys.stdout.isatty():
        return False
    if sys.platform == "win32":  # Windows Terminal / yeni konsol ANSI destekler; eski cmd için VT aç
        try:
            import ctypes
            k = ctypes.windll.kernel32
            h = k.GetStdHandle(-11)
            mod = ctypes.c_uint32()
            if k.GetConsoleMode(h, ctypes.byref(mod)):
                k.SetConsoleMode(h, mod.value | 0x0004)
                return True
        except Exception:
            return False
        return False
    return True


def _boya(metin: str, renk: str | None, renkli: bool) -> str:
    if not renkli or not renk:
        return metin
    return f"{_RENK[renk]}{metin}{_RENK['sifir']}"


def _buyukluk_rengi(b: float | None) -> str:
    if b is None:
        return "soluk"
    if b >= 5:
        return "kirmizi"
    if b >= 4:
        return "sari"
    return "yesil"


def _virgul(x: float, hane: int = 1) -> str:
    return f"{x:.{hane}f}".replace(".", ",")


def tablo(liste: list[Deprem], renkli: bool = False, uzaklik: bool = False) -> str:
    basliklar = ["Tarih (TSİ)", "Büy.", "Derinlik", "Yer", "Kaynak"]
    if uzaklik:
        basliklar.insert(3, "Uzaklık")
    satirlar = []
    for d in liste:
        b = f"{_virgul(d.buyukluk)} {d.buyukluk_turu}" if d.buyukluk is not None else "-"
        satir = [d.zaman.astimezone(TSI).strftime("%d.%m.%Y %H:%M:%S"), b,
                 f"{_virgul(d.derinlik_km)} km" if d.derinlik_km is not None else "-"]
        if uzaklik:
            satir.append(f"{_virgul(d.uzaklik_km, 0)} km" if d.uzaklik_km is not None else "-")
        satir += [d.yer, d.kaynak]
        satirlar.append((satir, _buyukluk_rengi(d.buyukluk)))
    genislik = [len(h) for h in basliklar]
    for satir, _ in satirlar:
        genislik = [max(g, len(h)) for g, h in zip(genislik, satir)]
    sag = {1, 2} | ({3} if uzaklik else set())  # sayı sütunları sağa yaslı

    def ciz(sol, orta, sag_uc, dolgu="─"):
        return sol + orta.join(dolgu * (g + 2) for g in genislik) + sag_uc

    def hucreler(satir):
        return " │ ".join(h.rjust(g) if i in sag else h.ljust(g) for i, (h, g) in enumerate(zip(satir, genislik)))

    out = [ciz("┌", "┬", "┐"), "│ " + _boya(hucreler(basliklar), "kalin", renkli) + " │", ciz("├", "┼", "┤")]
    for satir, renk in satirlar:
        govde = hucreler(satir)
        if renkli:  # sadece büyüklük sütununu boya
            h = list(satir)
            parcalar = []
            for i, (hucre, g) in enumerate(zip(h, genislik)):
                m = hucre.rjust(g) if i in sag else hucre.ljust(g)
                parcalar.append(_boya(m, renk, True) if i == 1 else m)
            govde = " │ ".join(parcalar)
        out.append("│ " + govde + " │")
    out.append(ciz("└", "┴", "┘"))
    return "\n".join(out)


def _json(liste: list[Deprem], kaynak: str) -> str:
    return json.dumps({"kaynak": kaynak, "adet": len(liste), "depremler": [d.sozluk() for d in liste]},
                      ensure_ascii=False, indent=2)


def _ayristirici() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="deprem", description="Türkiye'deki son depremler (Kandilli Rasathanesi ve AFAD). Bağımlılık yok.",
        epilog="Örnekler:  deprem --min 3 --il izmir   |   deprem --konum 41.01,28.98 --km 150   |   "
               "deprem --izle --min 4")
    p.add_argument("-n", "--adet", type=int, default=20, help="kaç deprem gösterilsin (varsayılan 20, 0 = hepsi)")
    p.add_argument("--min", dest="min_buyukluk", type=_sayi, metavar="BÜYÜKLÜK", help="en küçük büyüklük, örn. 3 ya da 3,5")
    p.add_argument("--il", help="il ya da yer adı, örn. izmir, 'ege denizi'")
    p.add_argument("--bolge", help="coğrafi bölge: marmara, ege, akdeniz, ic anadolu, karadeniz, dogu anadolu, guneydogu anadolu")
    p.add_argument("--konum", type=_konum, metavar="ENLEM,BOYLAM", help="bu noktaya uzaklığı göster, örn. 41.01,28.98")
    p.add_argument("--km", type=_sayi, help="--konum ile: en fazla bu kadar km uzaktakiler")
    p.add_argument("--saat", type=_sayi, help="son N saat")
    p.add_argument("--baslangic", type=_zaman, help="bu zamandan sonrakiler (TSİ), örn. 2026-12-01 ya da '2026-12-01 08:00'")
    p.add_argument("--bitis", type=_zaman, help="bu zamandan öncekiler (TSİ)")
    p.add_argument("--kaynak", choices=["otomatik", "kandilli", "afad"], default="otomatik",
                   help="otomatik: önce Kandilli, olmazsa AFAD (varsayılan)")
    p.add_argument("--json", action="store_true", help="tablo yerine JSON yazdır")
    p.add_argument("--renk", choices=["oto", "her-zaman", "asla"], default="oto", help="tablo renkleri")

    izle = p.add_argument_group("izleme")
    izle.add_argument("--izle", action="store_true", help="sürekli kontrol et, eşiği geçen yeni depremde bildir")
    izle.add_argument("--aralik", type=int, default=60, metavar="SANİYE", help="kontrol aralığı (varsayılan 60, en az 15)")
    izle.add_argument("--discord", metavar="WEBHOOK_URL", help="Discord webhook adresi (ya da DEPREM_DISCORD_WEBHOOK)")
    izle.add_argument("--telegram-token", metavar="TOKEN", help="Telegram bot token (ya da DEPREM_TELEGRAM_TOKEN)")
    izle.add_argument("--telegram-sohbet", metavar="CHAT_ID", help="Telegram sohbet kimliği (ya da DEPREM_TELEGRAM_SOHBET)")
    izle.add_argument("--masaustu-yok", action="store_true", help="masaüstü bildirimi gösterme")
    izle.add_argument("--bastan", action="store_true", help="izlemede ilk kontroldeki mevcut depremleri de bildir")
    p.add_argument("--surum", action="version", version=f"deprem-cli {__version__}")
    return p


def _pencere(a, simdi: datetime) -> tuple[datetime | None, datetime | None]:
    baslangic = a.baslangic
    if a.saat is not None:
        s = simdi - timedelta(hours=a.saat)
        baslangic = max(baslangic, s) if baslangic else s
    return baslangic, a.bitis


def _filtrele(a, liste, simdi):
    baslangic, bitis = _pencere(a, simdi)
    return filtrele(liste, min_buyukluk=a.min_buyukluk, il=a.il, bolge=a.bolge, konum=a.konum, km=a.km,
                    baslangic=baslangic, bitis=bitis)


def _uyar(uyarilar):
    for u in uyarilar:
        print(f"uyarı: {u}", file=sys.stderr)


def _listele(a) -> int:
    simdi = datetime.now(TSI)
    baslangic, bitis = _pencere(a, simdi)
    try:
        liste, kaynak, uyarilar = depremleri_al(a.kaynak, baslangic, bitis)
    except KaynakHatasi as e:
        print(f"hata: deprem verisi alınamadı: {e}", file=sys.stderr)
        return 1
    _uyar(uyarilar)
    try:
        secilen = _filtrele(a, liste, simdi)
    except ValueError as e:
        print(f"hata: {e}", file=sys.stderr)
        return 2
    if a.adet > 0:
        secilen = secilen[:a.adet]
    if a.json:
        print(_json(secilen, kaynak))
        return 0
    if not secilen:
        print(f"{kaynak}: bu filtrelerle deprem bulunamadı.")
        return 0
    print(tablo(secilen, _renkli_mi(a.renk), uzaklik=a.konum is not None))
    print(_boya(f"{len(secilen)} deprem · kaynak: {kaynak} · saatler Türkiye saati (TSİ)", "soluk",
                _renkli_mi(a.renk)))
    return 0


def izle(a, *, uyku=time.sleep, tur_siniri: int | None = None, cikti=None) -> int:
    """Belirli aralıklarla kontrol eder; eşiği geçen yeni depremde bildirim gönderir."""
    cikti = cikti or sys.stdout
    gorulen: set[str] = set()
    ilk = True
    onceki_kaynak = None
    son_uyarilar: list[str] = []
    tur = 0
    aralik = max(15, a.aralik)
    discord = a.discord or os.environ.get("DEPREM_DISCORD_WEBHOOK")
    tg_token = a.telegram_token or os.environ.get("DEPREM_TELEGRAM_TOKEN")
    tg_sohbet = a.telegram_sohbet or os.environ.get("DEPREM_TELEGRAM_SOHBET")
    if bool(tg_token) != bool(tg_sohbet):
        print("hata: Telegram için hem --telegram-token hem --telegram-sohbet gerekli", file=sys.stderr)
        return 2
    hedefler = ["masaüstü"] if not a.masaustu_yok else []
    hedefler += ["Discord"] if discord else []
    hedefler += ["Telegram"] if tg_token else []
    esik = f"{_virgul(a.min_buyukluk)}+" if a.min_buyukluk is not None else "hepsi"
    print(f"izleniyor: eşik {esik}, her {aralik} sn, bildirim: {', '.join(hedefler) or 'yok (sadece ekran)'} "
          f"· çıkmak için Ctrl+C", file=cikti, flush=True)
    try:
        while tur_siniri is None or tur < tur_siniri:
            tur += 1
            simdi = datetime.now(TSI)
            try:
                liste, kaynak, uyarilar = depremleri_al(a.kaynak)
                if uyarilar != son_uyarilar:  # aynı uyarıyı her turda tekrarlama
                    _uyar(uyarilar)
                son_uyarilar = uyarilar
                secilen = _filtrele(a, liste, simdi)
            except KaynakHatasi as e:
                print(f"{simdi:%H:%M:%S} uyarı: veri alınamadı, sonraki turda tekrar denenecek: {e}",
                      file=sys.stderr, flush=True)
                if tur_siniri is None or tur < tur_siniri:
                    uyku(aralik)
                continue
            except ValueError as e:
                print(f"hata: {e}", file=sys.stderr)
                return 2
            if not ilk and kaynak != onceki_kaynak:
                # Kaynak değişti (örn. Kandilli düştü, AFAD'a geçildi): aynı deprem iki kaynakta farklı
                # saat/yer ile gelir. Tekrar bildirmemek için bu turu yeni başlangıç say.
                print(f"{simdi:%H:%M:%S} uyarı: kaynak {onceki_kaynak} -> {kaynak} değişti, "
                      f"bu turdaki depremler bildirilmeden kaydedildi", file=sys.stderr, flush=True)
                ilk = True
            onceki_kaynak = kaynak
            yeniler = [d for d in secilen if d.kimlik not in gorulen]
            gorulen.update(d.kimlik for d in secilen)
            if ilk and not (a.bastan and tur == 1):
                print(f"{simdi:%H:%M:%S} başlangıç: {len(secilen)} mevcut deprem kaydedildi ({kaynak}), "
                      f"bundan sonrakiler bildirilecek", file=cikti, flush=True)
            elif yeniler:
                for d in reversed(yeniler):  # eskiden yeniye bildir
                    print("\n" + tablo([d], _renkli_mi(a.renk), uzaklik=a.konum is not None), file=cikti, flush=True)
                    print("\a", end="", file=cikti, flush=True)
                    for h in bildirim.gonder(d, masaustu_acik=not a.masaustu_yok, discord_webhook=discord,
                                             telegram_token=tg_token, telegram_sohbet=tg_sohbet):
                        print(f"uyarı: {h}", file=sys.stderr, flush=True)
            ilk = False
            if tur_siniri is None or tur < tur_siniri:
                uyku(aralik)
    except KeyboardInterrupt:
        print("\nizleme durduruldu", file=cikti)
    return 0


def main(argv: list[str] | None = None) -> int:
    for akis in (sys.stdout, sys.stderr):  # Windows'ta yönlendirilmiş çıktı cp1254 olabilir
        try:
            akis.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    p = _ayristirici()
    a = p.parse_args(argv)
    if a.km is not None and a.konum is None:
        p.error("--km için --konum ENLEM,BOYLAM da verilmeli")
    if a.adet < 0:
        p.error("--adet negatif olamaz")
    if a.izle:
        return izle(a)
    return _listele(a)


if __name__ == "__main__":
    sys.exit(main())
