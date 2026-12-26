import json
import re
import time
import urllib.request
from datetime import datetime, timezone

# Boutiques Shopify canadiennes utilisées pour bâtir le catalogue maître
SOURCES = [
    "https://www.atlas-machinery.com",
    "https://outilspierreberger.com",
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) RedVaultCatalogBot/1.0"
}

# Extrait le vrai SKU Milwaukee peu importe le préfixe (MIL-, MLW-, MWK-, etc.)
MILWAUKEE_SKU_REGEX = re.compile(
    r"(?i)(?:[A-Z]{2,5}[-_\s])?(\b\d{4}-\d{2}[A-Z0-9]*\b|\b\d{2}-\d{2}-\d{4}[A-Z0-9]*\b)"
)

def normalize_sku(text: str) -> str | None:
    if not text:
        return None
    match = MILWAUKEE_SKU_REGEX.search(text.upper())
    return match.group(1) if match else None

def detect_platform(title: str, tags: list[str]) -> str:
    combined = f"{title} {' '.join(tags)}".upper()
    if "MX FUEL" in combined or "MXF" in combined:
        return "MX FUEL"
    if "PACKOUT" in combined:
        return "PACKOUT"
    if "M18" in combined:
        return "M18"
    if "M12" in combined:
        return "M12"
    if "REDLITHIUM USB" in combined or "USB" in combined:
        return "USB"
    return "Outils à main & Accessoires"

def fetch_source_products(base_url: str, max_pages: int = 20) -> list[dict]:
    found = []
    for page in range(1, max_pages + 1):
        url = f"{base_url}/products.json?limit=250&page={page}"
        req = urllib.request.Request(url, headers=HEADERS)
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            print(f"Arrêt sur {base_url} page {page} : {e}")
            break

        products = data.get("products", [])
        if not products:
            break  # Plus de pages disponibles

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
                "platform": detect_platform(title, tags),
                "msrpCad": round(msrp, 2),
                "imageUrl": image_url,
            })

        time.sleep(0.5)  # Pause courtoise entre les pages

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
                # Garde le MSRP le plus élevé si le premier était en rabais, et complète l'image si manquante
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

    print(f"Terminé : {len(catalog_list)} outils Milwaukee enregistrés dans catalog_ca.json")

if __name__ == "__main__":
    main()
