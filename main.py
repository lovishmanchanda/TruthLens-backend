# main.py
from flask import Flask, request, jsonify
from flask_cors import CORS  # Allows Chrome Ext to talk to Python
from datetime import datetime
from sqlalchemy.sql import func

# Import your modules
from database import get_db, engine, Base, Seller, Product, PriceHistory
from trust_engine import calculate_trust_score
from sentiment_analyzer import analyze_review_sentiment

# Initialize App
app = Flask(__name__)
CORS(app) # Enable Cross-Origin Resource Sharing

# Ensure Tables Exist
Base.metadata.create_all(bind=engine)

@app.route('/analyze', methods=['POST'])
def analyze_product():
    """
    The Main Brain.
    Receives JSON data from Chrome Extension -> Returns Trust Score.
    """
    try:
        data = request.json
        print(f"🔎 Analyzing: {data.get('title')}")

        # 1. EXTRACT DATA FROM REQUEST
        # Role B (Chrome Ext) will send this data
        url = data.get('url')
        domain = data.get('domain') # e.g., "amazon.in"
        title = data.get('title')
        price = data.get('price')
        reviews = data.get('reviews', []) # List of strings
        page_text = data.get('page_text', "")
        
        db = next(get_db()) # Open Database Connection

        # 2. CHECK DATABASE (The Memory)
        # Is this seller blacklisted?
        seller = db.query(Seller).filter(Seller.domain == domain).first()
        
        if seller and seller.is_blacklisted:
            # INSTANT FAIL - Backend Reasoning Logic
            return jsonify({
                "status": "DANGER",
                "score": 0,
                "color": "RED",
                "breakdown": ["CRITICAL: Seller is in our Global Blacklist."]
            })

        # If seller doesn't exist, create them (Neutral start)
        if not seller:
            seller = Seller(domain=domain, trust_score=50)
            db.add(seller)
            db.commit()

        # --- 3. AI ANALYSIS (The "Chefs") ---
        
        # A. Get AI Sentiment Score
        ai_sentiment_stars = analyze_review_sentiment(reviews)

        # B. CALCULATE REAL MARKET PRICE (The Oracle Logic)
        # Logic: Find average price of products with SAME TITLE from TRUSTED SELLERS only.
        # trusted_score > 70 ensures we don't learn prices from scammers.
        
        avg_price_query = db.query(func.avg(PriceHistory.price))\
            .join(Product, PriceHistory.product_id == Product.id)\
            .join(Seller, Product.seller_id == Seller.id)\
            .filter(Product.title == title)\
            .filter(Seller.trust_score >= 70) 
            
        market_avg = avg_price_query.scalar()

        # Logic: If we have data, use it. If it's a brand new product, assume current price is fair.
        if market_avg:
            market_avg = float(market_avg)
            print(f"💰 Found Market Average for '{title}': ₹{market_avg}")
        else:
            market_avg = price
            print(f"🆕 New Product '{title}'. Setting baseline price: ₹{market_avg}")

        # C. Prepare logic input
        engine_input = {
            "title": title,
            "current_price": price,
            "market_avg_price": market_avg,  # <--- NOW USING REAL DATA
            "star_rating": data.get('star_rating', 0),
            "sentiment_score": ai_sentiment_stars,
            "page_text": page_text,
            "timer_reset_detected": data.get('timer_reset_detected', False)
        }
        
        # D. Calculate Final Score
        result = calculate_trust_score(engine_input, reviews)

        # 4. SAVE DATA (Learning)
        # Save this search to Price History so we get smarter
        # (Simple logic: Find or Create Product -> Add Price)
        product = db.query(Product).filter(Product.url == url).first()
        if not product:
            product = Product(title=title, url=url, seller_id=seller.id)
            db.add(product)
            db.commit()
            db.refresh(product)
        
        new_price = PriceHistory(product_id=product.id, price=price)
        db.add(new_price)
        db.commit()

        # 5. SEND RESPONSE
        print(f"✅ Analysis Done. Score: {result['final_score']}")
        return jsonify(result)

    except Exception as e:
        print(f"❌ Error: {e}")
        return jsonify({"error": str(e)}), 500

# Run the Server
if __name__ == '__main__':
    print("🚀 TruthLens Backend Running on http://localhost:5000")
    app.run(debug=True, port=5000)