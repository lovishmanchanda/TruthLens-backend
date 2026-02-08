# alternative_matcher.py
"""
Finds safer alternative products from the database based on product identity.
Uses fuzzy matching (thefuzz) for better model name matching.
Phase 2.1 enhanced version.
"""

from sqlalchemy.orm import Session
from sqlalchemy import func
from dataclasses import dataclass
from typing import List, Optional
import logging

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Try to import thefuzz for fuzzy matching
try:
    from thefuzz import fuzz
    FUZZY_ENABLED = True
    logger.info("Fuzzy matching enabled (thefuzz)")
except ImportError:
    FUZZY_ENABLED = False
    logger.warning("thefuzz not installed. Using basic matching. Install with: pip install thefuzz")

# Import local modules
from product_identifier import ProductIdentity
from database import Product, Seller, PriceHistory


@dataclass
class AlternativeProduct:
    """Represents a safer alternative product."""
    title: str
    url: str
    platform: str           # "amazon.in" or "flipkart.com"
    price: float
    trust_score: int
    reasons: List[str]      # Why this is safer
    image_url: Optional[str] = None  # Product image URL (Phase 2.1)


class AlternativeMatcherConfig:
    """Configuration for alternative matching."""
    MIN_TRUST_SCORE: int = 80           # Only suggest from trusted sellers
    MAX_ALTERNATIVES: int = 3           # Return at most 3 options
    MIN_CONFIDENCE: float = 0.6         # Minimum identity confidence to attempt matching
    FUZZY_THRESHOLD: int = 70           # Minimum fuzzy match score (0-100)
    # NOTE: Price tolerance removed - for scam remediation, we WANT to show
    # real market prices even if they're very different from the scam price


def _build_search_terms(identity: ProductIdentity) -> List[str]:
    """
    Build search terms from product identity for matching.
    Returns list of terms that should be present in alternative titles.
    """
    terms = []
    
    # Brand is mandatory
    if identity.brand:
        terms.append(identity.brand.lower())
    
    # Model words (first 2-3 significant words)
    if identity.model:
        model_words = identity.model.split()
        # Filter out very short words or numbers-only
        significant_words = [
            w for w in model_words 
            if len(w) > 1 and not w.isdigit()
        ][:3]
        terms.extend([w.lower() for w in significant_words])
    
    return terms


def _build_model_string(identity: ProductIdentity) -> str:
    """Build a normalized model string for fuzzy comparison."""
    parts = []
    if identity.brand:
        parts.append(identity.brand.lower())
    if identity.model:
        parts.append(identity.model.lower())
    return " ".join(parts)


def _calculate_fuzzy_match_score(
    alt_title: str,
    identity: ProductIdentity,
    search_terms: List[str]
) -> float:
    """
    Calculate how well an alternative matches using fuzzy matching.
    Returns score from 0.0 to 1.0.
    """
    alt_lower = alt_title.lower()
    
    if FUZZY_ENABLED:
        # Use fuzzy matching for better results
        model_string = _build_model_string(identity)
        
        # Token set ratio handles word order differences well
        fuzzy_score = fuzz.token_set_ratio(model_string, alt_lower)
        
        # Convert 0-100 to 0.0-1.0
        base_score = fuzzy_score / 100.0
        
        # Bonus for exact brand match
        if identity.brand and identity.brand.lower() in alt_lower:
            base_score = min(base_score + 0.1, 1.0)
        
        # Bonus for variant match
        if identity.variant:
            variant_lower = identity.variant.lower().replace(" ", "")
            alt_clean = alt_lower.replace(" ", "")
            if variant_lower in alt_clean:
                base_score = min(base_score + 0.1, 1.0)
        
        return base_score
    else:
        # Fallback to basic keyword matching
        matched = 0
        total = len(search_terms)
        
        if total == 0:
            return 0.0
        
        for term in search_terms:
            if term in alt_lower:
                matched += 1
        
        base_score = matched / total
        
        # Bonus for variant match
        if identity.variant:
            variant_lower = identity.variant.lower().replace(" ", "")
            alt_clean = alt_lower.replace(" ", "")
            if variant_lower in alt_clean:
                base_score += 0.1
        
        return min(base_score, 1.0)


def _build_reasons(
    seller_trust_score: int,
    alt_price: float,
    current_price: float,
    match_score: float
) -> List[str]:
    """Build list of reasons why this alternative is safer."""
    reasons = []
    
    # Trust score reason
    if seller_trust_score >= 90:
        reasons.append(f"Highly Trusted Seller (Score: {seller_trust_score})")
    else:
        reasons.append(f"Trusted Seller (Score: {seller_trust_score})")
    
    # Price comparison
    if alt_price < current_price * 0.95:
        savings = current_price - alt_price
        reasons.append(f"Lower Price (Save ₹{savings:,.0f})")
    elif alt_price <= current_price * 1.05:
        reasons.append(f"Similar Price (₹{alt_price:,.0f})")
    else:
        reasons.append(f"Fair Market Price (₹{alt_price:,.0f})")
    
    # Match quality
    if match_score >= 0.9:
        reasons.append("Exact Product Match")
    elif match_score >= 0.7:
        reasons.append("High Similarity Match")
    
    return reasons


def find_alternatives(
    identity: ProductIdentity,
    current_price: float,
    current_domain: str,
    db: Session,
    config: Optional[AlternativeMatcherConfig] = None
) -> List[AlternativeProduct]:
    """
    Finds safer alternative listings based on product identity.
    Uses fuzzy matching for better model name matching.
    Returns up to MAX_ALTERNATIVES products from trusted sellers.
    
    Args:
        identity: Extracted product identity
        current_price: Price of the flagged product
        current_domain: Domain of the flagged product (to exclude)
        db: Database session
        config: Optional configuration overrides
    
    Returns:
        List of AlternativeProduct, empty if no good matches found
    """
    if config is None:
        config = AlternativeMatcherConfig()
    
    # Check confidence threshold
    if identity.confidence < config.MIN_CONFIDENCE:
        logger.info(f"Identity confidence {identity.confidence:.2f} below threshold {config.MIN_CONFIDENCE}")
        return []
    
    # Must have at least brand to search
    if not identity.brand:
        logger.info("No brand identified, cannot find alternatives")
        return []
    
    # Build search terms
    search_terms = _build_search_terms(identity)
    if not search_terms:
        logger.info("No search terms generated")
        return []
    
    logger.info(f"Searching alternatives with terms: {search_terms} (Fuzzy: {FUZZY_ENABLED})")
    
    alternatives = []
    scored_alternatives = []  # For sorting by match score
    
    try:
        # --- BUILD QUERY ---
        # Find products from trusted sellers (excluding current domain)
        query = db.query(Product, Seller)\
            .join(Seller, Product.seller_id == Seller.id)\
            .filter(Seller.trust_score >= config.MIN_TRUST_SCORE)\
            .filter(Seller.domain != current_domain)\
            .filter(Seller.is_blacklisted == False)
        
        # Add brand filter (mandatory) - case insensitive
        brand_lower = identity.brand.lower()
        query = query.filter(
            func.lower(Product.title).contains(brand_lower)
        )
        
        # Execute query - get more than needed for fuzzy post-filtering
        results = query.limit(50).all()
        logger.info(f"Found {len(results)} potential alternatives from DB")
        
        # --- POST-PROCESSING WITH FUZZY MATCHING ---
        for product, seller in results:
            # Get latest price for this product
            latest_price_record = db.query(PriceHistory)\
                .filter(PriceHistory.product_id == product.id)\
                .order_by(PriceHistory.recorded_at.desc())\
                .first()
            
            if not latest_price_record:
                continue
            
            alt_price = float(latest_price_record.price)
            
            # NOTE: Price tolerance check removed for scam remediation
            # When a product is flagged as a scam (priced at ₹15,000 for an iPhone),
            # we WANT to show the real market price (₹159,900) as an alternative.
            # The price difference is the point - it shows the user what the real price should be!
            
            # Calculate fuzzy match score
            match_score = _calculate_fuzzy_match_score(product.title, identity, search_terms)
            
            # Require minimum match (using fuzzy threshold)
            min_score = config.FUZZY_THRESHOLD / 100.0 if FUZZY_ENABLED else 0.6
            if match_score < min_score:
                logger.debug(f"Match score {match_score:.2f} too low for {product.title}")
                continue
            
            # Build reasons list
            reasons = _build_reasons(
                seller.trust_score,
                alt_price,
                current_price,
                match_score
            )
            
            alt = AlternativeProduct(
                title=product.title,
                url=product.url,
                platform=seller.domain,
                price=alt_price,
                trust_score=seller.trust_score,
                reasons=reasons,
                image_url=product.image_url  # Include image URL
            )
            
            scored_alternatives.append((match_score, alt))
        
        # Sort by match score (highest first), then by trust score
        scored_alternatives.sort(key=lambda x: (x[0], x[1].trust_score), reverse=True)
        
        # Take top N alternatives
        alternatives = [alt for score, alt in scored_alternatives[:config.MAX_ALTERNATIVES]]
        
    except Exception as e:
        logger.error(f"Error finding alternatives: {e}")
        return []
    
    logger.info(f"Returning {len(alternatives)} alternatives")
    return alternatives


# --- TESTING ---
if __name__ == "__main__":
    from database import get_db, engine, Base
    from product_identifier import extract_product_identity
    
    # Create tables if not exist
    Base.metadata.create_all(bind=engine)
    
    db = next(get_db())
    
    print("=" * 70)
    print("ALTERNATIVE MATCHER TEST (Fuzzy Matching)")
    print(f"Fuzzy Enabled: {FUZZY_ENABLED}")
    print("=" * 70)
    
    # Test cases
    test_cases = [
        ("Apple iPhone 15 Pro Max 256GB Natural Titanium", "Smartphones"),
        ("Samsung Galaxy S24 Ultra", "Smartphones"),
        ("Sony WH-1000XM5 Headphones", "Audio"),
    ]
    
    for title, category in test_cases:
        print(f"\n{'='*70}")
        print(f"Searching: {title}")
        print("=" * 70)
        
        test_identity = extract_product_identity(title, category)
        print(f"  Brand: {test_identity.brand}")
        print(f"  Model: {test_identity.model}")
        print(f"  Confidence: {test_identity.confidence:.2f}")
        
        alts = find_alternatives(test_identity, 150000, "scam-shop.xyz", db)
        
        if alts:
            print(f"\n  Found {len(alts)} alternatives:")
            for i, alt in enumerate(alts, 1):
                print(f"    {i}. {alt.title[:50]}...")
                print(f"       Platform: {alt.platform} | Price: ₹{alt.price:,.0f}")
                print(f"       Reasons: {', '.join(alt.reasons)}")
        else:
            print("\n  No alternatives found.")
