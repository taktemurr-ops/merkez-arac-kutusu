#!/usr/bin/env python3
"""Google Play tek seferlik ürünlerini (yeni monetization.onetimeproducts API'si) toplu
oluşturur/günceller ve satın alma seçeneklerini etkinleştirir.

Kullanım: PLAY_JSON_KEY ortam değişkeni (hizmet hesabı JSON içeriği) ile
  python tool/play_products.py [--only paket_soneki] [--probe]

Fiyatlar FIYATLAR.md ile aynıdır: Türkiye TRY fiyatı esas alınır, diğer bölgeler
Google'ın fiyat dönüşümüyle (pricing:convertRegionPrices) doldurulur; ABD fiyatı USD
olarak ayrıca sabitlenir.
"""
import json
import os
import sys

from google.auth.transport.requests import AuthorizedSession
from google.oauth2 import service_account

BASE = "https://androidpublisher.googleapis.com/androidpublisher/v3/applications"

# ürün kimliği: (Türkçe ad, Türkçe açıklama, İngilizce ad, İngilizce açıklama, TRY, USD)
PRODUCTS = {
    "remove_ads": ("Reklamları kaldır", "Oyun arası reklamlar bu uygulamada kalıcı olarak kapanır.",
                   "Remove ads", "Interstitial ads are switched off in this app for good.", "99.99", "2.99"),
    "premium_pack": ("Premium paket", "Reklamsız kullanım ve ek ayrıcalıklar, kalıcı olarak.",
                     "Premium pack", "No ads plus extra perks, for good.", "249.99", "6.99"),
    "starter_pack": ("Başlangıç paketi", "Yeni başlayanlar için altın ve ipucu paketi.",
                     "Starter pack", "Coins and hints to get you started.", "39.99", "0.99"),
    "hint_pack": ("İpucu paketi", "Oyunlarda kullanabileceğin ek ipuçları.",
                  "Hint pack", "Extra hints to use in the games.", "59.99", "1.99"),
    "coins_small": ("Altın kesesi", "Oyun içi altın kesesi.",
                    "Coin pouch", "A pouch of in-game coins.", "59.99", "1.99"),
    "coins_large": ("Altın sandığı", "Bol miktarda oyun içi altın.",
                    "Coin chest", "A chest full of in-game coins.", "279.99", "7.99"),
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


def money(currency, value):
    units, _, frac = value.partition(".")
    frac = (frac + "000000000")[:9]
    return {"currencyCode": currency, "units": units, "nanos": int(frac)}


class Play:
    def __init__(self):
        info = json.loads(os.environ["PLAY_JSON_KEY"])
        creds = service_account.Credentials.from_service_account_info(
            info, scopes=["https://www.googleapis.com/auth/androidpublisher"])
        self.s = AuthorizedSession(creds)

    def call(self, method, url, **kw):
        r = self.s.request(method, url, timeout=60, **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"{r.status_code} {method} {url.split('/applications/')[-1]} {r.text[:300]}")
        return r.json() if r.text else {}


def build_product(play, pkg, sku):
    tr_t, tr_d, en_t, en_d, tl, usd = PRODUCTS[sku]
    try:
        conv = play.call("POST", f"{BASE}/{pkg}/pricing:convertRegionPrices",
                         json={"price": money("TRY", tl)})
    except RuntimeError as e:
        if not str(e).startswith("403"):
            raise
        # Fiyat dönüştürme izni yoksa: yalnız Türkiye (TRY) ve ABD (USD).
        conv = {"convertedRegionPrices": {"TR": {"price": money("TRY", tl)}, "US": {"price": money("USD", usd)}}}
    configs = []
    for region, rp in sorted(conv.get("convertedRegionPrices", {}).items()):
        price = rp["price"]
        if region == "TR":
            price = money("TRY", tl)
        elif region == "US":
            price = money("USD", usd)
        configs.append({"regionCode": region, "price": price, "availability": "AVAILABLE"})
    other = conv.get("convertedOtherRegionsPrice", {})
    po = {
        "purchaseOptionId": "default",
        "buyOption": {"legacyCompatible": True, "multiQuantityEnabled": False},
        "regionalPricingAndAvailabilityConfigs": configs,
    }
    if other.get("usdPrice") and other.get("eurPrice"):
        po["newRegionsConfig"] = {"usdPrice": other["usdPrice"], "eurPrice": other["eurPrice"],
                                  "availability": "AVAILABLE"}
    return {
        "packageName": pkg,
        "productId": sku,
        "listings": [
            {"languageCode": "tr-TR", "title": tr_t, "description": tr_d},
            {"languageCode": "en-US", "title": en_t, "description": en_d},
        ],
        "purchaseOptions": [po],
    }, conv.get("regionVersion", {}).get("version", "2022/02")


def upsert(play, pkg, sku):
    body, rver = build_product(play, pkg, sku)
    play.call("PATCH", f"{BASE}/{pkg}/oneTimeProducts/{sku}",
              params={"allowMissing": "true", "updateMask": "listings,purchaseOptions",
                      "regionsVersion.version": rver},
              json=body)
    play.call("POST", f"{BASE}/{pkg}/oneTimeProducts/{sku}/purchaseOptions:batchUpdateStates",
              json={"requests": [{"activatePurchaseOptionRequest": {
                  "packageName": pkg, "productId": sku, "purchaseOptionId": "default"}}]})


def main():
    play = Play()
    only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
    if "--probe" in sys.argv:
        pkg = "com.gamestudio100.merkez_bosta_ve_simulasyon"
        try:
            d = play.s.get("https://androidpublisher.googleapis.com/$discovery/rest?version=v3", timeout=60).json()
            r = d["resources"]["monetization"]["resources"]["onetimeproducts"]
            for k, v in r["methods"].items():
                print("PROBE path", k, v["httpMethod"], v["flatPath"], sorted(v.get("parameters", {})))
            for k, v in r.get("resources", {}).get("purchaseOptions", {}).get("methods", {}).items():
                print("PROBE path PO", k, v["httpMethod"], v["flatPath"])
            sch = d["schemas"]
            for n in ["OneTimeProductPurchaseOption", "OneTimeProductBuyPurchaseOption", "RegionalPricingAndAvailabilityConfig", "OneTimeProductPurchaseOptionNewRegionsConfig", "ActivatePurchaseOptionRequest", "UpdatePurchaseOptionStateRequest"]:
                if n in sch:
                    print("PROBE schema", n, sorted(sch[n].get("properties", {})))
        except Exception as e:  # noqa: BLE001
            print("PROBE disc HATA", str(e)[:200])
        try:
            print("PROBE list", str(play.call("GET", f"{BASE}/{pkg}/oneTimeProducts"))[:400])
            try:
                c = play.call("POST", f"{BASE}/{pkg}/pricing:convertRegionPrices", json={"price": money("TRY", "99.99")})
                print("PROBE convert OK", len(c.get("convertedRegionPrices", {})))
            except Exception as e:  # noqa: BLE001
                print("PROBE convert HATA", str(e)[:200])
            body, rver = build_product(play, pkg, "remove_ads")
            print("PROBE body regions", len(body["purchaseOptions"][0]["regionalPricingAndAvailabilityConfigs"]), rver)
            upsert(play, pkg, "remove_ads")
            print("PROBE upsert TAMAM")
        except Exception as e:  # noqa: BLE001
            print("PROBE HATA", str(e)[:900])
        return 0
    ok = fail = skip = 0
    for name, skus in PACKAGES.items():
        if only and only != name:
            continue
        pkg = "com.gamestudio100.merkez_" + name
        for sku in skus:
            try:
                upsert(play, pkg, sku)
                print("TAMAM", pkg, sku)
                ok += 1
            except Exception as e:  # noqa: BLE001
                msg = str(e)
                if msg.startswith("404") or "not found" in msg.lower():
                    print("ATLANDI (Play'de yok)", pkg)
                    skip += 1
                    break
                print("HATA", pkg, sku, msg[:500])
                fail += 1
    print(f"Sonuç: {ok} tamam, {skip} uygulama atlandı, {fail} hata")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
