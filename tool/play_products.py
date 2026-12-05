#!/usr/bin/env python3
"""Google Play tek seferlik ürünlerini (uygulama içi ürünler) toplu oluşturur/günceller.

Kullanım: PLAY_JSON_KEY ortam değişkeni (hizmet hesabı JSON içeriği) ile
  python tool/play_products.py [--dry-run]

Fiyatlar FIYATLAR.md ile aynıdır. Varsayılan fiyat TRY; diğer ülkeler
Google'ın otomatik dönüşümüyle, ABD fiyatı ayrıca USD olarak ayarlanır.
"""
import json
import os
import sys

from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

DRY = "--dry-run" in sys.argv

# ürün kimliği: (Türkçe ad, Türkçe açıklama, TRY, USD)
PRODUCTS = {
    "remove_ads": ("Reklamları kaldır", "Oyun arası reklamlar bu uygulamada kalıcı olarak kapanır.", "99.99", "2.99"),
    "premium_pack": ("Premium paket", "Reklamsız kullanım ve ek ayrıcalıklar, kalıcı olarak.", "249.99", "6.99"),
    "starter_pack": ("Başlangıç paketi", "Yeni başlayanlar için altın ve ipucu paketi.", "39.99", "0.99"),
    "hint_pack": ("İpucu paketi", "Oyunlarda kullanabileceğin ek ipuçları.", "59.99", "1.99"),
    "coins_small": ("Altın kesesi", "Oyun içi altın kesesi.", "59.99", "1.99"),
    "coins_large": ("Altın sandığı", "Bol miktarda oyun içi altın.", "279.99", "7.99"),
}
GAME = list(PRODUCTS)
APP = ["remove_ads", "premium_pack"]
KIDS = ["remove_ads"]

PACKAGES = {
    "arcade_klasikleri": GAME, "bilgi_yarismasi": GAME, "blok_oyunlari": GAME,
    "bosta_ve_simulasyon": GAME, "bulmaca_oyunlari": GAME, "eslestirme_oyunlari": GAME,
    "kart_oyunlari": GAME, "kelime_oyunlari": GAME, "masa_oyunlari": GAME,
    "muzik_ve_ritim": GAME, "ozgun_oyunlar": GAME, "parti_ve_aile": GAME,
    "strateji_ve_roguelike": GAME, "zihin_antrenmani": GAME,
    "egitici_ve_cocuk": KIDS,
    "arac_kutusu": APP, "egitim_ve_yasam": APP, "finans_ve_hesaplama": APP,
    "fotograf_video_ve_ses": APP, "kisisellestirme": APP, "saglik_ve_spor": APP, "verimlilik": APP,
}


def micros(v):
    return str(int(round(float(v) * 1_000_000)))


def body(pkg, sku):
    title, desc, tl, usd = PRODUCTS[sku]
    return {
        "packageName": pkg,
        "sku": sku,
        "status": "active",
        "purchaseType": "managedUser",
        "defaultLanguage": "tr-TR",
        "listings": {
            "tr-TR": {"title": title, "description": desc},
            "en-US": {"title": title, "description": desc},
        },
        "defaultPrice": {"priceMicros": micros(tl), "currency": "TRY"},
        "prices": {"US": {"priceMicros": micros(usd), "currency": "USD"}},
    }


def main():
    info = json.loads(os.environ["PLAY_JSON_KEY"])
    creds = service_account.Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/androidpublisher"])
    api = build("androidpublisher", "v3", credentials=creds, cache_discovery=False)
    if "--probe" in sys.argv:
        pkg = "com.gamestudio100.merkez_bosta_ve_simulasyon"
        for label, fn in [
            ("inappproducts.list", lambda: api.inappproducts().list(packageName=pkg).execute()),
            ("onetimeproducts.list", lambda: api.monetization().onetimeproducts().list(packageName=pkg).execute()),
            ("edits.insert", lambda: api.edits().insert(packageName=pkg, body={}).execute()),
        ]:
            try:
                print("PROBE", label, "OK", str(fn())[:300])
            except Exception as e:  # noqa: BLE001
                print("PROBE", label, "HATA", str(e)[:400])
        return 0
    ok = fail = skip = 0
    for name, skus in PACKAGES.items():
        pkg = "com.gamestudio100.merkez_" + name
        for sku in skus:
            b = body(pkg, sku)
            if DRY:
                print("DRY", pkg, sku)
                continue
            try:
                try:
                    api.inappproducts().insert(
                        packageName=pkg, body=b, autoConvertMissingPrices=True).execute()
                    print("TAMAM (yeni)", pkg, sku)
                except HttpError as e:
                    if e.resp.status != 409 and "already exists" not in str(e).lower():
                        raise
                    api.inappproducts().patch(
                        packageName=pkg, sku=sku, body=b, autoConvertMissingPrices=True).execute()
                    print("TAMAM (güncellendi)", pkg, sku)
                ok += 1
            except HttpError as e:
                msg = str(e)
                if "not found" in msg.lower() or e.resp.status == 404:
                    print("ATLANDI (Play'de yok)", pkg, sku)
                    skip += 1
                    break
                print("HATA", pkg, sku, e.resp.status, msg[:400])
                fail += 1
    print(f"Sonuç: {ok} tamam, {skip} uygulama atlandı, {fail} hata")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
