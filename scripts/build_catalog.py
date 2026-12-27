import json
import re
import statistics
import time
import urllib.request
from datetime import datetime, timezone

# 9 détaillants canadiens officiels (nom exact = celui des Options dans RedVault)
RETAILERS = [
    ("Atlas Tools & Machinery", "https://www.atlas-machinery.com"),
    ("BC Fasteners & Tools", "https://bcfasteners.com"),
    ("Outils Pierre Berger", "https://outilspierreberger.com"),
    ("Wise Line Tools", "https://wiselinetools.ca"),
    ("Preston Hardware", "https://www.prestonhardware.com"),
    ("TEGS Tools", "https://tegstools.com"),
    ("Squares Hardware", "https://squareshardware.ca"),
    ("Adam's Tarp & Tool", "https://adamstarpandtool.com"),
    ("Interline Hardware", "https://interlinehardware.com"),
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "fr-CA,fr;q=0.9,en-CA;q=0.8,en;q=0.7",
}

MILWAUKEE_SKU_REGEX = re.compile(
    r"(?i)(?:[A-Z]{2,5}[-_\s])?(\b\d{4}-\d{2}[A-Z0-9]*\b|\b\d{2}-\d{2}-\d{4}[A-Z0-9]*\b)"
)

KEEP_ACCESSORY_PREFIXES = ("48-11-", "48-59-", "48-22-")
BARE_TOOL_KEYWORDS = ("tool only", "bare tool", "outil seul", "case only", "coffret seulement")

def normalize_sku(text: str) -> str | None:
    if not text:
        return None
    match = MILWAUKEE_SKU_REGEX.search(text.upper())
    return match.group(1) if match else None

def detect_platform(title: str, tags: list[str], sku: str) -> str:
    combined = f"{title} {' '.join(tags)}".upper()
    if "MX FUEL" in combined or "MXF" in combined:
        return "MX FUEL"
    if "PACKOUT" in combined or sku.startswith("48-22-"):
        return "PACKOUT"
    if "M18" in combined:
        return "M18"
    if "M12" in combined:
        return "M12"
    if "REDLITHIUM USB" in combined or "USB" in combined:
        return "USB"
    return "Outils & Équipement"

def is_kit_sku(sku: str) -> bool:
    # Ex: 3697-22, 2904-22CT (ne se termine pas par -20 et n'est pas un accessoire 48-/49-)
    return bool(re.match(r"^\d{4}-(?!20\b)\d{2}", sku))

def fetch_url_json(url: str) -> dict | None:
    req = urllib.request.Request(url, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        print(f"  -> Erreur {url} ({e})")
        return None

def fetch_retailer_products(retailer_name: str, base_url: str, max_pages: int = 15) -> list[dict]:
    found = []
    endpoint_prefix = f"{base_url}/collections/milwaukee/products.json"
    test_data = fetch_url_json(f"{endpoint_prefix}?limit=10&page=1")
    if not test_data or not test_data.get("products"):
        endpoint_prefix = f"{base_url}/products.json"

    for page in range(1, max_pages + 1):
        data = fetch_url_json(f"{endpoint_prefix}?limit=250&page={page}")
        if not data:
            break

        products = data.get("products", [])
        if not products:
            break

        for p in products:
            vendor = (p.get("vendor") or "").lower()
            title = (p.get("title") or "").strip()
            handle = p.get("handle") or ""
            if "milwaukee" not in vendor and "milwaukee" not in title.lower():
                continue

            variants = p.get("variants") or []
            if not variants:
                continue

            images = p.get("images") or []
            image_url = images[0].get("src") if images else None
            tags = p.get("tags") or []
            if isinstance(tags, str):
                tags = [t.strip() for t in tags.split(",")]

            for v in variants:
                v_title = v.get("title") or ""
                # Priorité absolue au SKU exact de la variante
                sku = normalize_sku(v.get("sku", ""))
                if not sku and len(variants) == 1:
                    sku = normalize_sku(title) or normalize_sku(handle)
                if not sku:
                    continue

                # Exclut les consommables (lames, mèches, etc.) sauf batteries, chargeurs, PACKOUT
                #if sku.startswith(("48-", "49-")) and not sku.startswith(KEEP_ACCESSORY_PREFIXES):
                 #   continue

                # Cohérence Kit vs Outil seul
                full_title_lower = f"{title} {v_title}".lower()
                if is_kit_sku(sku) and any(k in full_title_lower for k in BARE_TOOL_KEYWORDS):
                    continue

                try:
                    price = float(v.get("price") or 0)
                    compare_at = float(v.get("compare_at_price") or 0)
                except (ValueError, TypeError):
                    continue

                if price <= 0:
                    continue

                variant_id = v.get("id")
                product_url = f"{base_url}/products/{handle}"
                if variant_id:
                    product_url += f"?variant={variant_id}"

                found.append({
                    "sku": sku,
                    "name": title,
                    "platform": detect_platform(title, tags, sku),
                    "imageUrl": image_url,
                    "retailer": retailer_name,
                    "price": round(price, 2),
                    "compareAtPrice": round(compare_at, 2) if compare_at > price else None,
                    "inStock": bool(v.get("available", True)),
                    "url": product_url,
                })

        time.sleep(0.35)

    print(f"OK {retailer_name} : {len(found)} offres Milwaukee retenues")
    return found

def main():
    catalog_by_sku = {}
    offers_by_sku = {}

    for retailer_name, base_url in RETAILERS:
        print(f"Lecture de {retailer_name} ({base_url})...")
        items = fetch_retailer_products(retailer_name, base_url)

        for item in items:
            sku = item["sku"]
            if sku not in catalog_by_sku:
                catalog_by_sku[sku] = {
                    "sku": sku,
                    "name": item["name"],
                    "platform": item["platform"],
                    "msrpCad": item["compareAtPrice"] or item["price"],
                    "imageUrl": item["imageUrl"],
                }
            elif not catalog_by_sku[sku]["imageUrl"] and item["imageUrl"]:
                catalog_by_sku[sku]["imageUrl"] = item["imageUrl"]

            # Garde la meilleure offre par détaillant pour un même SKU
            sku_offers = offers_by_sku.setdefault(sku, {})
            existing_offer = sku_offers.get(retailer_name)
            if not existing_offer or item["price"] < existing_offer["price"]:
                sku_offers[retailer_name] = {
                    "retailer": retailer_name,
                    "price": item["price"],
                    "compareAtPrice": item["compareAtPrice"],
                    "inStock": item["inStock"],
                    "url": item["url"],
                }

    # Calcul du PDSF médian + filtre anti-aberration (< 45 % du PDSF)
    prices_output = {}
    for sku, retailer_map in offers_by_sku.items():
        offers = list(retailer_map.values())
        regular_prices = [max(o["price"], o["compareAtPrice"] or 0.0) for o in offers]
        median_msrp = round(statistics.median(regular_prices), 2)

        # Met à jour le MSRP du catalogue avec la médiane réelle
        catalog_by_sku[sku]["msrpCad"] = median_msrp

        # Filtre les prix aberrants (ex: boîte vide ou erreur à -70 %)
        valid_offers = [o for o in offers if o["price"] >= median_msrp * 0.45]
        if not valid_offers:
            valid_offers = offers

        valid_offers.sort(key=lambda x: x["price"])
        prices_output[sku] = {
            "msrpCad": median_msrp,
            "retailerCount": len(valid_offers),
            "offers": valid_offers,
        }

    now_iso = datetime.now(timezone.utc).isoformat()
    catalog_list = sorted(catalog_by_sku.values(), key=lambda x: (x["platform"], x["sku"]))

    with open("catalog_ca.json", "w", encoding="utf-8") as f:
        json.dump({
            "lastUpdated": now_iso,
            "totalTools": len(catalog_list),
            "tools": catalog_list,
        }, f, indent=2, ensure_ascii=False)

    with open("prices_ca.json", "w", encoding="utf-8") as f:
        json.dump({
            "lastUpdated": now_iso,
            "totalSkus": len(prices_output),
            "prices": prices_output,
        }, f, separators=(",", ":"), ensure_ascii=False)

    print(f"Terminé : {len(catalog_list)} outils dans catalog_ca.json et {len(prices_output)} SKU dans prices_ca.json")

if __name__ == "__main__":
    main()
