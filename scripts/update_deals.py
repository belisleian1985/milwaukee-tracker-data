import json
import re
import time
import urllib.request
import urllib.parse
from datetime import datetime, timezone

# 1. Liste des modèles Milwaukee à surveiller (ajoute tes SKU ici)
TARGET_SKUS = [
    "2736-20",
    "2727-20",
    "2904-20",
    "2953-20",
    "2967-20",
    "48-11-1850",
    "48-11-1880",
]

# 2. Les 18 détaillants de milwaukeetool.ca
RETAILERS = [
    # --- Boutiques Shopify (API JSON directe) ---
    {"name": "Atlas Tools & Machinery", "base_url": "https://www.atlas-machinery.com", "type": "shopify"},
    {"name": "BC Fasteners & Tools", "base_url": "https://bcfasteners.com", "type": "shopify"},
    {"name": "Outils Pierre Berger (OPB)", "base_url": "https://outilspierreberger.com", "type": "shopify"},
    {"name": "Wise Line Tools", "base_url": "https://wiselinetools.com", "type": "shopify"},
    {"name": "Preston Hardware", "base_url": "https://www.prestonhardware.com", "type": "shopify"},
    {"name": "TEGS Tools", "base_url": "https://tegstools.com", "type": "shopify"},
    {"name": "Squares Hardware", "base_url": "https://squareshardware.ca", "type": "shopify"},
    {"name": "Adam's Tarp & Tool", "base_url": "https://adamstarpandtool.com", "type": "shopify"},
    {"name": "Interline Hardware", "base_url": "https://interlinehardware.com", "type": "shopify"},

    # --- Autres plateformes (Recherche HTML + JSON-LD) ---
    {"name": "KMS Tools", "base_url": "https://www.kmstools.com", "search_path": "/catalogsearch/result/?q={q}", "type": "html"},
    {"name": "Mississauga Hardware (MHC)", "base_url": "https://www.mississaugahardware.com", "search_path": "/search?q={q}", "type": "html"},
    {"name": "Construction Fasteners & Tools", "base_url": "https://cf-t.com", "search_path": "/catalogsearch/result/?q={q}", "type": "html"},
    {"name": "Placide Mathieu", "base_url": "https://www.placidemathieu.com", "search_path": "/fr/catalogsearch/result/?q={q}", "type": "html"},
    {"name": "JCCayer.com", "base_url": "https://www.jccayer.com", "search_path": "/search?q={q}", "type": "html"},
    {"name": "OhCanadasupply.ca", "base_url": "https://www.ohcanadasupply.ca", "search_path": "/search?q={q}", "type": "html"},
    {"name": "Hansler Smith", "base_url": "https://www.hanslersmith.com", "search_path": "/search?q={q}", "type": "html"},
    {"name": "Federated Tool Supply", "base_url": "https://www.federatedtool.com", "search_path": "/search?q={q}", "type": "html"},
    {"name": "The Home Depot Canada", "base_url": "https://www.homedepot.ca", "search_path": "/search?q={q}", "type": "html"},
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Accept-Language": "fr-CA,fr;q=0.9,en-CA;q=0.8,en;q=0.7",
}

# Extrait le vrai SKU Milwaukee peu importe le préfixe (ex: MIL-2727-20, MLW_2736-20, 48-11-1850)
MILWAUKEE_SKU_REGEX = re.compile(
    r"(?i)(?:[A-Z]{2,5}[-_\s])?(\b\d{4}-\d{2}[A-Z0-9]*\b|\b\d{2}-\d{2}-\d{4}[A-Z0-9]*\b)"
)

def normalize_sku(text: str) -> str | None:
    if not text:
        return None
    match = MILWAUKEE_SKU_REGEX.search(text.upper())
    return match.group(1) if match else None

def fetch_shopify(retailer: dict, sku: str) -> list[dict]:
    deals = []
    query = urllib.parse.quote(f"Milwaukee {sku}")
    url = f"{retailer['base_url']}/search/suggest.json?q={query}&resources[type]=product&resources[limit]=5"
    req = urllib.request.Request(url, headers=HEADERS)

    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        print(f"[Shopify] {retailer['name']} ({sku}) ignoré : {e}")
        return deals

    products = data.get("resources", {}).get("results", {}).get("products", [])
    for p in products:
        title = p.get("title", "")
        found_sku = normalize_sku(title) or normalize_sku(p.get("handle", "")) or normalize_sku(p.get("url", ""))
        if found_sku != sku.upper():
            continue

        try:
            price = float(p.get("price", 0))
            compare_at = float(p.get("compare_at_price_max") or 0)
        except (ValueError, TypeError):
            continue

        if price <= 0:
            continue

        product_url = p.get("url", "")
        if product_url.startswith("/"):
            product_url = retailer["base_url"] + product_url

        deals.append({
            "sku": sku.upper(),
            "title": title,
            "retailer": retailer["name"],
            "price": round(price, 2),
            "regularPrice": round(compare_at, 2) if compare_at > price else None,
            "currency": "CAD",
            "url": product_url,
            "inStock": p.get("available", True),
            "updatedAt": datetime.now(timezone.utc).isoformat()
        })

    return deals

def fetch_html_fallback(retailer: dict, sku: str) -> list[dict]:
    deals = []
    query = urllib.parse.quote(sku)
    url = retailer["base_url"] + retailer["search_path"].format(q=query)
    req = urllib.request.Request(url, headers=HEADERS)

    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
    except Exception as e:
        print(f"[HTML] {retailer['name']} ({sku}) bloqué ou inaccessible : {e}")
        return deals

    # Recherche des blocs JSON-LD structurés contenant un prix et le bon SKU
    ld_blocks = re.findall(r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', html, re.S | re.I)
    for block in ld_blocks:
        try:
            data = json.loads(block.strip())
        except Exception:
            continue

        items = data if isinstance(data, list) else [data]
        for item in items:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name", ""))
            item_sku = str(item.get("sku", ""))
            if normalize_sku(name) != sku.upper() and normalize_sku(item_sku) != sku.upper():
                continue

            offers = item.get("offers", {})
            if isinstance(offers, list) and offers:
                offers = offers[0]
            if not isinstance(offers, dict):
                continue

            try:
                price = float(offers.get("price", 0))
            except (ValueError, TypeError):
                continue

            if price > 0:
                deals.append({
                    "sku": sku.upper(),
                    "title": name or f"Milwaukee {sku}",
                    "retailer": retailer["name"],
                    "price": round(price, 2),
                    "regularPrice": None,
                    "currency": "CAD",
                    "url": offers.get("url") or url,
                    "inStock": "InStock" in str(offers.get("availability", "InStock")),
                    "updatedAt": datetime.now(timezone.utc).isoformat()
                })
                return deals

    return deals

def main():
    all_deals = []
    for sku in TARGET_SKUS:
        for retailer in RETAILERS:
            if retailer["type"] == "shopify":
                results = fetch_shopify(retailer, sku)
            else:
                results = fetch_html_fallback(retailer, sku)
            all_deals.extend(results)
            time.sleep(0.4)

    all_deals.sort(key=lambda x: (x["sku"], x["price"]))

    output = {
        "lastUpdated": datetime.now(timezone.utc).isoformat(),
        "deals": all_deals
    }

    with open("deals_ca.json", "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2, ensure_ascii=False)

    print(f"Terminé : {len(all_deals)} offres trouvées et enregistrées dans deals_ca.json")

if __name__ == "__main__":
    main()
