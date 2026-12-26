import json
import re
import time
import urllib.request
from datetime import datetime, timezone

# Boutiques canadiennes à interroger
SOURCES = [
    "https://bcfasteners.com",
    "https://wiselinetools.com",
    "https://tegstools.com",
    "https://squareshardware.ca",
    "https://adamstarpandtool.com",
    "https://interlinehardware.com",
    "https://www.atlas-machinery.com",
    "https://outilspierreberger.com",
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "fr-CA,fr;q=0.9,en-CA;q=0.8,en;q=0.7",
}

MILWAUKEE_SKU_REGEX = re.compile(
    r"(?i)(?:[A-Z]{2,5}[-_\s])?(\b\d{4}-\d{2}[A-Z0-9]*\b|\b\d{2}-\d{2}-\d{4}[A-Z0-9]*\b)"
)

# Préfixes 48-/49- à conserver (Batteries, Chargeurs, PACKOUT)
KEEP_ACCESSORY_PREFIXES = ("48-11-", "48-59-", "48-22-")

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

def fetch_url_json(url: str) -> dict | None:
    req = urllib.request.Request(url, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        print(f"  -> Impossible de lire {url} ({e})")
        return None

def fetch_source_products(base_url: str, max_pages: int = 15) -> list[dict]:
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
            title = p.get("title") or ""
            if "milwaukee" not in vendor and "milwaukee" not in title.lower():
                continue

            variants = p.get("variants") or []
            if not variants:
                continue

            v = variants[0]
            sku = normalize_sku(v.get("sku", "")) or normalize_sku(title) or normalize_sku(p.get("handle", ""))
            if not sku:
                continue

            # Exclut les consommables/accessoires (lames, mèches, EPI, etc.)
            if sku.startswith(("48-", "49-")) and not sku.startswith(KEEP_ACCESSORY_PREFIXES):
                continue

            try:
                price = float(v.get("price") or 0)
                compare_at = float(v.get("compare_at_price") or 0)
            except (ValueError, TypeError):
                continue

            msrp = max(price, compare_at)
            if msrp <= 0:
                continue

            images = p.get("images") or []
            image_url = images[0].get("src") if images else None
            tags = p.get("tags") or []
            if isinstance(tags, str):
                tags = [t.strip() for t in tags.split(",")]

            found.append({
                "sku": sku,
                "name": title.strip(),
                "platform": detect_platform(title, tags, sku),
                "msrpCad": round(msrp, 2),
                "imageUrl": image_url,
            })

        time.sleep(0.4)

    print(f"OK {base_url} : {len(found)} outils Milwaukee retenus")
    return found

def main():
    catalog_by_sku = {}

    for source in SOURCES:
        print(f"Lecture de {source}...")
        items = fetch_source_products(source)
        for item in items:
            sku = item["sku"]
            if sku not in catalog_by_sku:
                catalog_by_sku[sku] = item
            else:
                existing = catalog_by_sku[sku]
                if item["msrpCad"] > existing["msrpCad"]:
                    existing["msrpCad"] = item["msrpCad"]
                if not existing["imageUrl"] and item["imageUrl"]:
                    existing["imageUrl"] = item["imageUrl"]

    catalog_list = sorted(catalog_by_sku.values(), key=lambda x: (x["platform"], x["sku"]))

    output = {
        "lastUpdated": datetime.now(timezone.utc).isoformat(),
        "totalTools": len(catalog_list),
        "tools": catalog_list
    }

    with open("catalog_ca.json", "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2, ensure_ascii=False)

    print(f"Terminé : {len(catalog_list)} outils uniques enregistrés dans catalog_ca.json")

if __name__ == "__main__":
    main()
