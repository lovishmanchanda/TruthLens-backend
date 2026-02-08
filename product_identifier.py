# product_identifier.py
"""
Extracts structured product identity (Brand, Model, Category, Variant) from raw product data.
Used by Phase 2 to identify products for alternative matching.
"""

import re
from dataclasses import dataclass
from typing import Optional, Dict, Any, List

@dataclass
class ProductIdentity:
    """Represents extracted product identity."""
    brand: Optional[str] = None
    model: Optional[str] = None
    category: Optional[str] = None      # e.g., "Smartphones", "Laptops"
    variant: Optional[str] = None       # e.g., "256GB", "8GB RAM"
    confidence: float = 0.0             # 0.0 to 1.0

# Known brand patterns (expand as needed)
KNOWN_BRANDS: List[str] = [
    # Smartphones
    "apple", "samsung", "oneplus", "xiaomi", "realme", "oppo", "vivo",
    "google", "motorola", "nokia", "asus", "nothing", "iqoo", "poco",
    # Laptops
    "lenovo", "hp", "dell", "acer", "msi", "microsoft",
    # Audio
    "boat", "jbl", "sony", "bose", "sennheiser", "marshall", "skullcandy",
    "noise", "boult", "zebronics",
    # Other Electronics
    "lg", "panasonic", "philips", "whirlpool", "haier"
]

# Storage/RAM/Size patterns
VARIANT_PATTERNS: List[str] = [
    r'(\d+)\s*GB',          # 128GB, 256 GB
    r'(\d+)\s*TB',          # 1TB, 2 TB
    r'(\d+)\s*GB\s*RAM',    # 8GB RAM
    r'(\d+)\s*MP',          # Camera megapixels
    r'(\d+)\s*inch',        # Screen size
    r'(\d+)\s*"',           # Screen size alternative
]

# Words to exclude from model name extraction
MODEL_STOP_WORDS: List[str] = [
    "with", "and", "for", "new", "latest", "original", "genuine",
    "black", "white", "blue", "red", "green", "gold", "silver", "grey", "gray",
    "titanium", "purple", "pink", "yellow", "orange",
    "free", "combo", "pack", "bundle", "offer", "sale", "deal"
]


def _clean_text(text: str) -> str:
    """Remove extra whitespace and normalize text."""
    return " ".join(text.split()).strip()


def _extract_brand_from_title(title_lower: str) -> Optional[str]:
    """Extract brand from title by matching against known brands."""
    for brand in KNOWN_BRANDS:
        # Check for exact word match to avoid false positives
        # e.g., "boat" shouldn't match "about"
        pattern = rf'\b{re.escape(brand)}\b'
        if re.search(pattern, title_lower):
            return brand.capitalize()
    return None


def _extract_variant(title: str) -> Optional[str]:
    """Extract storage/RAM/size variant from title."""
    variants = []
    for pattern in VARIANT_PATTERNS:
        matches = re.findall(pattern, title, re.IGNORECASE)
        for match in matches:
            # Get the full match with unit
            full_match = re.search(pattern, title, re.IGNORECASE)
            if full_match:
                variants.append(full_match.group(0).upper().replace(" ", ""))
    
    # Return most significant variant (usually storage for phones)
    if variants:
        # Prioritize GB variants for phones/storage
        gb_variants = [v for v in variants if 'GB' in v and 'RAM' not in v]
        if gb_variants:
            return gb_variants[0]
        return variants[0]
    return None


def _extract_model_from_title(title: str, brand: Optional[str], variant: Optional[str]) -> Optional[str]:
    """
    Extract model name from title.
    Strategy: Take words after brand, before variant/color words.
    """
    if not brand:
        return None
    
    title_lower = title.lower()
    brand_lower = brand.lower()
    
    # Find where brand name ends
    brand_match = re.search(rf'\b{re.escape(brand_lower)}\b', title_lower)
    if not brand_match:
        return None
    
    # Get text after brand
    after_brand = title[brand_match.end():].strip()
    
    # Split into words and filter
    words = after_brand.split()
    model_words = []
    
    for word in words:
        word_lower = word.lower().strip('(),.-')
        
        # Stop at variant patterns
        if re.match(r'\d+\s*(GB|TB|RAM|MP|inch)', word, re.IGNORECASE):
            break
        
        # Stop at stop words (colors, common words)
        if word_lower in MODEL_STOP_WORDS:
            break
        
        # Skip parenthetical content
        if word.startswith('(') or word.endswith(')'):
            continue
        
        # Keep alphanumeric model identifiers
        if len(word) > 0:
            model_words.append(word)
        
        # Limit to first 4 meaningful words
        if len(model_words) >= 4:
            break
    
    if model_words:
        return _clean_text(" ".join(model_words))
    return None


def _extract_category_from_hint(category_hint: str) -> Optional[str]:
    """Extract simplified category from breadcrumb or hint."""
    if not category_hint:
        return None
    
    # Common category mappings
    category_keywords = {
        "smartphone": "Smartphones",
        "mobile": "Smartphones",
        "phone": "Smartphones",
        "laptop": "Laptops",
        "notebook": "Laptops",
        "headphone": "Audio",
        "earphone": "Audio",
        "earbud": "Audio",
        "speaker": "Audio",
        "tablet": "Tablets",
        "watch": "Smartwatches",
        "television": "TVs",
        "tv": "TVs",
        "camera": "Cameras"
    }
    
    hint_lower = category_hint.lower()
    for keyword, category in category_keywords.items():
        if keyword in hint_lower:
            return category
    
    # If no match, return last part of breadcrumb
    parts = category_hint.split(">")
    if parts:
        return parts[-1].strip()
    return None


def extract_product_identity(
    title: str,
    category_hint: str = "",
    structured_data: Optional[Dict[str, Any]] = None
) -> ProductIdentity:
    """
    Extracts brand, model, category, variant from product title.
    Uses structured_data (JSON-LD) if available for higher confidence.
    
    Args:
        title: Product title from the page
        category_hint: Category breadcrumb from the page
        structured_data: JSON-LD Product data if available
    
    Returns:
        ProductIdentity with extracted fields and confidence score
    """
    identity = ProductIdentity()
    
    if not title:
        return identity
    
    title = _clean_text(title)
    title_lower = title.lower()

    # --- PRIORITY 1: Use Structured Data (JSON-LD) if available ---
    if structured_data and isinstance(structured_data, dict):
        # Extract brand from structured data
        brand_data = structured_data.get("brand")
        if isinstance(brand_data, dict):
            identity.brand = brand_data.get("name")
        elif isinstance(brand_data, str):
            identity.brand = brand_data
        
        # Extract model from structured data
        identity.model = structured_data.get("model") or structured_data.get("name")
        
        # Extract category
        sd_category = structured_data.get("category")
        if sd_category:
            identity.category = _extract_category_from_hint(sd_category)
        
        # If we got brand and model from structured data, high confidence
        if identity.brand and identity.model:
            # Clean up model if it's the full title
            if len(identity.model) > 50:
                # Model is probably the full title, extract real model
                identity.model = _extract_model_from_title(title, identity.brand, None)
            
            identity.variant = _extract_variant(title)
            identity.confidence = 0.9
            return identity

    # --- PRIORITY 2: Regex Extraction from Title ---
    
    # Brand Detection
    if not identity.brand:
        identity.brand = _extract_brand_from_title(title_lower)

    # Variant Detection (Storage/RAM)
    identity.variant = _extract_variant(title)
    
    # Model Extraction
    if not identity.model:
        identity.model = _extract_model_from_title(title, identity.brand, identity.variant)

    # Category from hint
    if not identity.category:
        identity.category = _extract_category_from_hint(category_hint)

    # --- Confidence Calculation ---
    confidence = 0.0
    if identity.brand:
        confidence += 0.4
    if identity.model and len(identity.model) > 2:
        confidence += 0.4
    if identity.variant:
        confidence += 0.1
    if identity.category:
        confidence += 0.1
    
    identity.confidence = min(confidence, 1.0)

    return identity


# --- TESTING ---
if __name__ == "__main__":
    test_cases = [
        ("Apple iPhone 15 Pro Max 256GB Natural Titanium", "Electronics > Mobiles"),
        ("Samsung Galaxy S24 Ultra 12GB RAM 512GB Storage Black", "Smartphones"),
        ("boAt Rockerz 450 Bluetooth On Ear Headphones with Mic", "Audio"),
        ("OnePlus Nord CE 3 Lite 5G (Pastel Lime, 8GB RAM, 128GB Storage)", ""),
        ("Generic Phone Case for iPhone 15", "Accessories"),
        ("Lenovo IdeaPad Gaming 3 Intel Core i5 11th Gen 15.6 inch FHD", "Laptops"),
        ("Sony WH-1000XM5 Wireless Noise Cancelling Headphones", ""),
    ]
    
    print("=" * 70)
    print("PRODUCT IDENTITY EXTRACTION TEST")
    print("=" * 70)
    
    for title, category in test_cases:
        result = extract_product_identity(title, category)
        print(f"\nTitle: {title}")
        print(f"Category Hint: {category}")
        print(f"  Brand: {result.brand}")
        print(f"  Model: {result.model}")
        print(f"  Variant: {result.variant}")
        print(f"  Category: {result.category}")
        print(f"  Confidence: {result.confidence:.2f}")
        print("-" * 70)
