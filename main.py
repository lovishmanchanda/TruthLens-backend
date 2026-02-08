# main.py
"""
TruthLens Backend API v2.1
The main Flask application that orchestrates product trust analysis.
Includes Phase 2.1 enhancements: currency normalization, image URL handling.
"""

from flask import Flask, request, jsonify
from flask_cors import CORS  # Allows Chrome Ext to talk to Python
from datetime import datetime, timedelta
from sqlalchemy.sql import func
import re
import logging

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Import your modules
from database import get_db, engine, Base, Seller, Product, PriceHistory
from trust_engine import calculate_trust_score
from sentiment_analyzer import analyze_review_sentiment
from remedial_engine import get_remediation, should_remediate
from currency_utils import parse_price_with_currency, detect_currency_from_domain

# Initialize App
app = Flask(__name__)
CORS(app)  # Enable Cross-Origin Resource Sharing

# Ensure Tables Exist
Base.metadata.create_all(bind=engine)


# --- UTILITY FUNCTIONS ---

def parse_price(price_input, domain: str = None):
    """
    Converts various price formats to float with currency detection.
    Uses currency_utils for proper currency normalization.
    
    Args:
        price_input: Price as string, int, or float
        domain: Optional domain for currency detection
    
    Returns:
        tuple: (price_in_original_currency, price_in_inr, currency_code)
    """
    parsed = parse_price_with_currency(price_input, domain)
    return parsed.amount, parsed.normalized_inr, parsed.currency


def check_seller_age_warning(seller, db):
    """
    Check if seller is new and potentially risky.
    
    Args:
        seller: Seller model instance
        db: Database session
    
    Returns:
        str or None: Warning message if seller is new, else None
    """
    if not seller or not seller.created_at:
        return None
    
    try:
        # Handle timezone-aware datetime
        now = datetime.now(seller.created_at.tzinfo) if seller.created_at.tzinfo else datetime.now()
        seller_age = (now - seller.created_at).days
        
        if seller_age < 7 and seller.trust_score < 70:
            return f"WARNING: New seller (only {seller_age} days old)"
    except Exception as e:
        logger.warning(f"Error checking seller age: {e}")
    
    return None


# --- MAIN API ENDPOINT ---

@app.route('/analyze', methods=['POST'])
def analyze_product():
    """
    The Main Brain.
    Receives JSON data from Chrome Extension -> Returns Trust Score.
    
    Phase 2 Addition: Also returns remediation data when score < 40.
    """
    try:
        data = request.json
        if not data:
            return jsonify({"error": "No JSON data provided"}), 400
        
        title = data.get('title', '')
        logger.info(f"🔎 Analyzing: {title[:50]}...")

        # 1. EXTRACT DATA FROM REQUEST
        url = data.get('url')
        domain = data.get('domain', '')  # e.g., "amazon.in"
        reviews = data.get('reviews', [])  # List of strings
        page_text = data.get('page_text', '')
        
        # Phase 2: New fields
        category_hint = data.get('category', '')
        structured_data = data.get('structured_data', {})
        
        # Parse price with currency detection (Phase 2.1)
        price_raw, price_inr, currency = parse_price(data.get('price'), domain)
        price = price_inr  # Use INR-normalized price for comparison
        
        # Phase 2.1: Image URL
        image_url = data.get('image_url', '')
        
        if not url or not domain:
            return jsonify({"error": "Missing required fields: url, domain"}), 400
        
        db = next(get_db())  # Open Database Connection

        # 2. CHECK DATABASE (The Memory)
        # Is this seller blacklisted?
        seller = db.query(Seller).filter(Seller.domain == domain).first()
        
        if seller and seller.is_blacklisted:
            # INSTANT FAIL - Backend Reasoning Logic
            logger.warning(f"⛔ Blacklisted seller detected: {domain}")
            return jsonify({
                "status": "DANGER",
                "final_score": 0,
                "color": "RED",
                "breakdown": ["CRITICAL: Seller is in our Global Blacklist."],
                "remediation": None
            })

        # If seller doesn't exist, create them (Neutral start)
        if not seller:
            seller = Seller(domain=domain, trust_score=50)
            db.add(seller)
            db.commit()
            db.refresh(seller)
            logger.info(f"🆕 New seller created: {domain}")

        # --- 3. AI ANALYSIS (The "Chefs") ---
        
        # A. Get AI Sentiment Score
        ai_sentiment_stars = analyze_review_sentiment(reviews)
        logger.info(f"💭 Sentiment Score: {ai_sentiment_stars}/5")

        # B. CALCULATE REAL MARKET PRICE (The Oracle Logic)
        # Logic: Find average price of products with SAME TITLE from TRUSTED SELLERS only.
        avg_price_query = db.query(func.avg(PriceHistory.price))\
            .join(Product, PriceHistory.product_id == Product.id)\
            .join(Seller, Product.seller_id == Seller.id)\
            .filter(Product.title == title)\
            .filter(Seller.trust_score >= 70)
            
        market_avg = avg_price_query.scalar()

        # Logic: If we have data, use it. If it's a brand new product, assume current price is fair.
        if market_avg:
            market_avg = float(market_avg)
            logger.info(f"💰 Found Market Average for '{title[:30]}...': ₹{market_avg:,.0f}")
        else:
            market_avg = price
            logger.info(f"🆕 New Product. Setting baseline price: ₹{market_avg:,.0f}")

        # C. Prepare logic input
        engine_input = {
            "title": title,
            "current_price": price,
            "market_avg_price": market_avg,
            "star_rating": float(data.get('star_rating', 0)),
            "sentiment_score": ai_sentiment_stars,
            "page_text": page_text,
            "timer_reset_detected": data.get('timer_reset_detected', False)
        }
        
        # D. Calculate Final Score
        result = calculate_trust_score(engine_input, reviews)
        
        # Add seller age warning if applicable
        seller_warning = check_seller_age_warning(seller, db)
        if seller_warning:
            result['breakdown'].append(seller_warning)

        # --- 4. PHASE 2: REMEDIATION ---
        remediation_data = None
        
        if should_remediate(result['final_score']):
            logger.info(f"🔄 Score {result['final_score']} < 40, triggering remediation...")
            
            remediation_result = get_remediation(
                title=title,
                price=price,
                domain=domain,
                category_hint=category_hint,
                structured_data=structured_data,
                db=db
            )
            
            remediation_data = {
                "has_alternatives": remediation_result.has_alternatives,
                "identity_confidence": remediation_result.identity_confidence,
                "identity_summary": remediation_result.identity_summary,
                "alternatives": remediation_result.alternatives,
                "message": remediation_result.message
            }
            
            if remediation_result.has_alternatives:
                logger.info(f"✅ Found {len(remediation_result.alternatives)} alternatives")
            else:
                logger.info(f"ℹ️ No alternatives: {remediation_result.message}")

        # --- 5. SAVE DATA (Learning) ---
        # Save this search to Price History so we get smarter
        try:
            product = db.query(Product).filter(Product.url == url).first()
            if not product:
                product = Product(
                    title=title,
                    url=url,
                    seller_id=seller.id,
                    image_url=image_url if image_url else None  # Phase 2.1
                )
                db.add(product)
                db.commit()
                db.refresh(product)
            elif image_url and not product.image_url:
                # Update image_url if we have it now but didn't before
                product.image_url = image_url
                db.commit()
            
            # Save price in INR-normalized form
            new_price = PriceHistory(product_id=product.id, price=price)
            db.add(new_price)
            db.commit()
            logger.info(f"💾 Saved: {title[:30]}... @ ₹{price:,.0f} ({currency})")
        except Exception as e:
            logger.error(f"Error saving to database: {e}")
            db.rollback()

        # --- 6. SEND RESPONSE ---
        response_data = {
            "final_score": result['final_score'],
            "status": result['status'],
            "color": result['color'],
            "breakdown": result['breakdown'],
            "remediation": remediation_data  # Phase 2: Always include (may be None)
        }
        
        logger.info(f"✅ Analysis Done. Score: {result['final_score']}")
        return jsonify(response_data)

    except Exception as e:
        logger.error(f"❌ Error: {e}", exc_info=True)
        return jsonify({"error": str(e)}), 500


# --- HEALTH CHECK ENDPOINT ---

@app.route('/health', methods=['GET'])
def health_check():
    """Simple health check endpoint."""
    return jsonify({
        "status": "healthy",
        "version": "2.1.0",  # Phase 2.1
        "timestamp": datetime.now().isoformat()
    })


# Run the Server
if __name__ == '__main__':
    print("=" * 50)
    print("🚀 TruthLens Backend v2.1 (Phase 2.1 - Enhanced)")
    print("=" * 50)
    print("📍 Running on http://localhost:5000")
    print("📝 Endpoints:")
    print("   POST /analyze - Analyze product trust")
    print("   GET  /health  - Health check")
    print("=" * 50)
    app.run(debug=True, port=5000)