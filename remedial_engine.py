# remedial_engine.py
"""
Orchestrates the full Phase 2 remediation flow.
Combines product identity extraction with alternative matching.
"""

from dataclasses import dataclass, asdict
from typing import List, Optional, Dict, Any
from sqlalchemy.orm import Session
import logging

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Import local modules
from product_identifier import extract_product_identity, ProductIdentity
from alternative_matcher import find_alternatives, AlternativeProduct, AlternativeMatcherConfig
from database import Product, ProductIdentityCache


@dataclass
class RemediationResult:
    """Result of the remediation process."""
    has_alternatives: bool
    identity_confidence: float
    identity_summary: str           # e.g., "Apple iPhone 15 Pro Max 256GB"
    alternatives: List[Dict]        # List of AlternativeProduct as dicts
    message: str                    # User-facing explanation


class RemediationConfig:
    """Configuration for remediation engine."""
    DANGER_THRESHOLD: int = 40      # Trigger remediation when score < this
    MIN_IDENTITY_CONFIDENCE: float = 0.6  # Minimum confidence to show alternatives


def _build_identity_summary(identity: ProductIdentity) -> str:
    """Build human-readable summary from identity."""
    parts = []
    if identity.brand:
        parts.append(identity.brand)
    if identity.model:
        parts.append(identity.model)
    if identity.variant:
        parts.append(identity.variant)
    return " ".join(parts) if parts else "Unknown Product"


def _format_alternative(alt: AlternativeProduct) -> Dict[str, Any]:
    """Convert AlternativeProduct to dictionary for JSON response."""
    return {
        "title": alt.title,
        "url": alt.url,
        "platform": alt.platform,
        "price": alt.price,
        "trust_score": alt.trust_score,
        "reasons": alt.reasons,
        "image_url": alt.image_url  # Phase 2.1: Include image URL
    }


def _save_identity_cache(
    product_url: str,
    identity: ProductIdentity,
    db: Session
) -> None:
    """
    Save extracted identity to cache for faster future lookups.
    
    Args:
        product_url: URL of the product (to find product_id)
        identity: Extracted ProductIdentity
        db: Database session
    """
    try:
        # Find product by URL
        product = db.query(Product).filter(Product.url == product_url).first()
        if not product:
            logger.debug(f"Product not in DB yet, skipping cache save: {product_url[:50]}")
            return
        
        # Check if cache already exists
        existing = db.query(ProductIdentityCache).filter(
            ProductIdentityCache.product_id == product.id
        ).first()
        
        if existing:
            # Update existing cache
            existing.brand = identity.brand
            existing.model = identity.model
            existing.category = identity.category
            existing.variant = identity.variant
            existing.confidence = identity.confidence
            logger.debug(f"Updated identity cache for product {product.id}")
        else:
            # Create new cache entry
            cache_entry = ProductIdentityCache(
                product_id=product.id,
                brand=identity.brand,
                model=identity.model,
                category=identity.category,
                variant=identity.variant,
                confidence=identity.confidence
            )
            db.add(cache_entry)
            logger.info(f"Saved identity cache for product {product.id}: {identity.brand} {identity.model}")
        
        db.commit()
    except Exception as e:
        logger.error(f"Error saving identity cache: {e}")
        db.rollback()


def get_remediation(
    title: str,
    price: float,
    domain: str,
    category_hint: str,
    structured_data: Optional[Dict[str, Any]],
    db: Session,
    config: Optional[RemediationConfig] = None
) -> RemediationResult:
    """
    Main entry point for Phase 2 remediation.
    Called by main.py when trust_score < DANGER_THRESHOLD.
    
    Args:
        title: Product title from the page
        price: Current product price
        domain: Seller domain (to exclude from alternatives)
        category_hint: Category breadcrumb from page
        structured_data: JSON-LD Product data if available
        db: Database session
        config: Optional configuration overrides
    
    Returns:
        RemediationResult with alternatives (if found) and explanations
    """
    if config is None:
        config = RemediationConfig()
    
    logger.info(f"Starting remediation for: {title[:50]}...")
    
    # Step 1: Extract product identity
    try:
        identity = extract_product_identity(title, category_hint, structured_data)
        logger.info(f"Extracted identity - Brand: {identity.brand}, Model: {identity.model}, Confidence: {identity.confidence:.2f}")
    except Exception as e:
        logger.error(f"Error extracting product identity: {e}")
        return RemediationResult(
            has_alternatives=False,
            identity_confidence=0.0,
            identity_summary="",
            alternatives=[],
            message="Error analyzing product identity."
        )
    
    identity_summary = _build_identity_summary(identity)
    
    # Step 2: Check confidence threshold
    if identity.confidence < config.MIN_IDENTITY_CONFIDENCE:
        logger.info(f"Identity confidence {identity.confidence:.2f} below threshold")
        return RemediationResult(
            has_alternatives=False,
            identity_confidence=identity.confidence,
            identity_summary=identity_summary,
            alternatives=[],
            message="We couldn't confidently identify this product to suggest safer options."
        )
    
    # Step 3: Find alternatives
    try:
        matcher_config = AlternativeMatcherConfig()
        alternatives = find_alternatives(identity, price, domain, db, matcher_config)
    except Exception as e:
        logger.error(f"Error finding alternatives: {e}")
        return RemediationResult(
            has_alternatives=False,
            identity_confidence=identity.confidence,
            identity_summary=identity_summary,
            alternatives=[],
            message="Error searching for alternatives."
        )
    
    # Step 4: Format response
    if not alternatives:
        logger.info("No alternatives found")
        return RemediationResult(
            has_alternatives=False,
            identity_confidence=identity.confidence,
            identity_summary=identity_summary,
            alternatives=[],
            message="No verified safer alternatives found in our database."
        )
    
    # Success - format alternatives
    formatted_alternatives = [_format_alternative(alt) for alt in alternatives]
    
    message = f"Found {len(alternatives)} safer alternative"
    if len(alternatives) > 1:
        message += "s"
    message += f" for {identity_summary}."
    
    logger.info(message)
    
    return RemediationResult(
        has_alternatives=True,
        identity_confidence=identity.confidence,
        identity_summary=identity_summary,
        alternatives=formatted_alternatives,
        message=message
    )


def should_remediate(trust_score: int, config: Optional[RemediationConfig] = None) -> bool:
    """
    Check if remediation should be triggered based on trust score.
    
    Args:
        trust_score: The calculated trust score (0-100)
        config: Optional configuration overrides
    
    Returns:
        True if remediation should be attempted
    """
    if config is None:
        config = RemediationConfig()
    return trust_score < config.DANGER_THRESHOLD


# --- TESTING ---
if __name__ == "__main__":
    from database import get_db, engine, Base
    
    # Create tables if not exist
    Base.metadata.create_all(bind=engine)
    
    db = next(get_db())
    
    print("=" * 70)
    print("REMEDIAL ENGINE TEST")
    print("=" * 70)
    
    # Test Case 1: Scam product
    print("\nTest 1: Scam iPhone")
    result = get_remediation(
        title="iPhone 15 Pro Max First Copy 256GB",
        price=15000,
        domain="scam-shop.xyz",
        category_hint="Smartphones",
        structured_data={"brand": {"name": "Apple"}},
        db=db
    )
    
    print(f"Has Alternatives: {result.has_alternatives}")
    print(f"Identity Confidence: {result.identity_confidence:.2f}")
    print(f"Identity Summary: {result.identity_summary}")
    print(f"Message: {result.message}")
    if result.alternatives:
        for i, alt in enumerate(result.alternatives, 1):
            print(f"  Alt {i}: {alt['title'][:40]}... @ ₹{alt['price']:,.0f}")
    
    print("\n" + "-" * 70)
    
    # Test Case 2: Unknown product (low confidence)
    print("\nTest 2: Unknown/Generic Product")
    result2 = get_remediation(
        title="Best Quality Mobile Phone Cover Case",
        price=500,
        domain="random-shop.com",
        category_hint="Accessories",
        structured_data=None,
        db=db
    )
    
    print(f"Has Alternatives: {result2.has_alternatives}")
    print(f"Identity Confidence: {result2.identity_confidence:.2f}")
    print(f"Message: {result2.message}")
