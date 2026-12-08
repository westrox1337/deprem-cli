# deprem-cli

Terminalden Türkiye'deki son depremler. Veri: **Kandilli Rasathanesi** (son 500 deprem listesi) ve
**AFAD**'ın herkese açık deprem servisi. Bağımlılık yok.

```
$ deprem -n 5
┌─────────────────────┬────────┬──────────┬───────────────────────────────────┬────────┐
│ Tarih (TSİ)         │   Büy. │ Derinlik │ Yer                               │ Kaynak │
├─────────────────────┼────────┼──────────┼───────────────────────────────────┼────────┤
│ 08.12.2026 19:36:29 │ 2,6 ML │  11,2 km │ Van Gölü - [02.13 km] Tuşba (Van) │ AFAD   │
│ 08.12.2026 19:04:28 │ 1,2 ML │   7,1 km │ Karatay (Konya)                   │ AFAD   │
│ ...
```

## Kullanım

```
deprem                                  son 20 deprem
deprem -n 50                            son 50
deprem --min 3                          3,0 ve üstü
deprem --il izmir                       il ya da yer adı (İZMİR, izmir, İzmir fark etmez)
deprem --bolge ege                      bölge: marmara, ege, akdeniz, ic anadolu, karadeniz,
                                        dogu anadolu, guneydogu anadolu
deprem --konum 41.01,28.98              bu noktaya uzaklığı da göster
deprem --konum 41.01,28.98 --km 150     bu noktaya 150 km içindekiler
deprem --saat 24                        son 24 saat
deprem --baslangic 2026-12-01 --bitis 2026-12-03
deprem --kaynak afad                    sadece AFAD (kandilli / otomatik)
deprem --json                           JSON çıktı
```

Filtreler birlikte kullanılabilir: `deprem --min 3,5 --bolge dogu --saat 48`.

## İzleme ve bildirim

```
deprem --izle --min 4                   her 60 sn kontrol et, 4+ yeni depremde masaüstü bildirimi
deprem --izle --min 3 --aralik 30 --il van
deprem --izle --min 4 --discord https://discord.com/api/webhooks/...
deprem --izle --min 4 --telegram-token 123:ABC --telegram-sohbet 987654
```

- İlk kontrolde o an listedeki depremler sadece kaydedilir, bildirilmez (`--bastan` ile onlar da bildirilir).
- Masaüstü bildirimi: Windows (PowerShell balonu), macOS (`osascript`), Linux (`notify-send`).
  `--masaustu-yok` ile kapatılır; her durumda ekrana yazılır ve terminal zili çalar.
- Webhook adresleri ve token komut satırı yerine ortam değişkeninden de okunur:
  `DEPREM_DISCORD_WEBHOOK`, `DEPREM_TELEGRAM_TOKEN`, `DEPREM_TELEGRAM_SOHBET`.

## Python'dan

```python
from deprem import depremleri_al, filtrele

liste, kaynak, uyarilar = depremleri_al()          # kaynak: "Kandilli" ya da "AFAD"
for d in filtrele(liste, min_buyukluk=3, il="izmir"):
    print(d.zaman, d.buyukluk, d.buyukluk_turu, d.yer)
```

## Bilmen gerekenler

- `--kaynak otomatik` (varsayılan) önce Kandilli'yi dener, ulaşılamazsa AFAD'a geçer ve bunu
  `uyarı:` satırıyla söyler.
- Saatler **Türkiye saati (TSİ)** olarak gösterilir. Kandilli TSİ, AFAD UTC yayınlar; AFAD saatleri TSİ'ye çevrilir.
- Büyüklük: Kandilli'de ML, yoksa Mw, yoksa MD gösterilir (hepsi JSON'da `buyuklukler` içinde).
  AFAD'da AFAD'ın verdiği tür (ML, Mw ...) gösterilir. İki kurumun büyüklükleri aynı deprem için farklı olabilir.
- Kandilli listesi son 500 depremi içerir. Daha eski bir tarih aralığı için `--kaynak afad` kullan;
  `--baslangic`/`--bitis` AFAD'a gönderilir.
- `--il` il adıyla eşleşir; yer metninde geçen adı da bulur (örn. `--il "ege denizi"`).
- Veriler kurumların hızlı/ön çözümleridir, sonradan revize edilebilir. Resmî ve acil durumlar için
  AFAD ve Kandilli'nin kendi duyurularını esas alın.

## Kurulum ve test

```
pip install .
pip install pytest
python -m pytest      # internete çıkmaz, kaydedilmiş örnek yanıtlarla çalışır
```

Lisans: MIT
