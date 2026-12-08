"""İzleme modunda bildirim: masaüstü bildirimi, Discord webhook, Telegram. Bağımlılık yok."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

from deprem import Deprem, turkce_saat


def mesaj(d: Deprem) -> str:
    b = f"{d.buyukluk:.1f} {d.buyukluk_turu}" if d.buyukluk is not None else "büyüklük yok"
    derinlik = f", derinlik {d.derinlik_km:.1f} km" if d.derinlik_km is not None else ""
    return f"Deprem: {b} — {d.yer}\n{turkce_saat(d.zaman)} TSİ{derinlik} ({d.kaynak})"


def _calistir(komut: list[str], **kw) -> bool:
    try:
        return subprocess.run(komut, timeout=10, capture_output=True, **kw).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def masaustu(baslik: str, govde: str) -> bool:
    """İşletim sisteminin bildirimini dener (Windows PowerShell, macOS osascript, Linux notify-send)."""
    if sys.platform == "win32":
        # Metin ortam değişkeniyle geçer; komut satırına gömülmez (tırnak/enjeksiyon sorunu olmaz).
        betik = (
            "Add-Type -AssemblyName System.Windows.Forms, System.Drawing;"
            "$n = New-Object System.Windows.Forms.NotifyIcon;"
            "$n.Icon = [System.Drawing.SystemIcons]::Warning; $n.Visible = $true;"
            "$n.ShowBalloonTip(10000, $env:DEPREM_BILDIRIM_BASLIK, $env:DEPREM_BILDIRIM_GOVDE, 'Warning');"
            "Start-Sleep -Seconds 10; $n.Dispose()"
        )
        ortam = dict(os.environ, DEPREM_BILDIRIM_BASLIK=baslik, DEPREM_BILDIRIM_GOVDE=govde)
        try:  # balon görünsün diye betik bekler; izleme döngüsü beklemesin diye arka planda
            subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-Command", betik],
                             env=ortam, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except OSError:
            return False
    if sys.platform == "darwin" and shutil.which("osascript"):
        kacis = lambda s: s.replace("\\", "\\\\").replace('"', '\\"')
        return _calistir(["osascript", "-e",
                          f'display notification "{kacis(govde)}" with title "{kacis(baslik)}"'])
    if shutil.which("notify-send"):
        return _calistir(["notify-send", "-u", "critical", baslik, govde])
    return False


def _post(url: str, veri: bytes, tur: str) -> None:
    istek = urllib.request.Request(url, data=veri, headers={"Content-Type": tur,
                                                            "User-Agent": "deprem-cli"})
    with urllib.request.urlopen(istek, timeout=15) as r:
        r.read()


def discord(webhook: str, metin: str) -> None:
    _post(webhook, json.dumps({"content": metin[:2000]}).encode("utf-8"), "application/json")


def telegram(token: str, sohbet: str, metin: str) -> None:
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    veri = urllib.parse.urlencode({"chat_id": sohbet, "text": metin}).encode("utf-8")
    _post(url, veri, "application/x-www-form-urlencoded")


def gonder(d: Deprem, *, masaustu_acik: bool = True, discord_webhook: str | None = None,
           telegram_token: str | None = None, telegram_sohbet: str | None = None) -> list[str]:
    """Bildirimleri gönderir; başarısız olanların açıklamasını döndürür (hata fırlatmaz)."""
    metin = mesaj(d)
    hatalar = []
    if masaustu_acik and not masaustu("deprem-cli", metin):
        hatalar.append("masaüstü bildirimi gösterilemedi")
    if discord_webhook:
        try:
            discord(discord_webhook, metin)
        except (urllib.error.URLError, OSError, ValueError) as e:
            hatalar.append(f"Discord webhook başarısız: {_gizle(str(e), discord_webhook)}")
    if telegram_token and telegram_sohbet:
        try:
            telegram(telegram_token, telegram_sohbet, metin)
        except (urllib.error.URLError, OSError, ValueError) as e:
            hatalar.append(f"Telegram bildirimi başarısız: {_gizle(str(e), telegram_token)}")
    return hatalar


def _gizle(metin: str, sir: str) -> str:
    return metin.replace(sir, "***") if sir else metin
