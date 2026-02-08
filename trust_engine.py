# trust_engine.py
from sentiment_analyzer import analyze_review_sentiment
from scoring_rules import TrustScoreConfig

def calculate_trust_score(product_data, reviews_list):
    """
    Analyzes product data and calculates a Trust Score (0-100).
    
    Expected 'product_data' dictionary format:
    {
        "title": "Nike Air Max 90",
        "current_price": 2500,
        "market_avg_price": 8000,
        "star_rating": 4.8,
        "sentiment_score": 2.1,  # (Calculated separately via NLP)
        "page_text": "Hurry! Only 2 left. Deal expires in 5 mins."
    }
    """
    
    config = TrustScoreConfig()
    score = config.STARTING_SCORE
    report = [] # To store WHY points were deducted (Explainability)

    # --- 1. KEYWORD CHECK (The "Instant Kill") ---
    # We convert title to lowercase to make matching easier
    title_lower = product_data['title'].lower()
    
    for bad_word in config.RESTRICTED_KEYWORDS:
        if bad_word in title_lower:
            score -= config.KEYWORD_PENALTY
            report.append(f"DETECTED RESTRICTED KEYWORD: '{bad_word}' (-{config.KEYWORD_PENALTY})")
            # If we find one, we usually don't need to check more, but let's keep going for full report.

    # --- 2. PRICE ANOMALY CHECK ---
    price = product_data['current_price']
    market_avg = product_data['market_avg_price']
    
    # Check if Too Low (Scam)
    if price < (market_avg * config.PRICE_TOO_LOW_THRESHOLD):
        score -= config.PRICE_TOO_LOW_PENALTY
        report.append(f"PRICE SUSPICIOUSLY LOW: {price} is < 50% of market avg {market_avg} (-{config.PRICE_TOO_LOW_PENALTY})")
        
    # Check if Too High (Scalper)
    elif price > (market_avg * config.PRICE_TOO_HIGH_THRESHOLD):
        score -= config.PRICE_TOO_HIGH_PENALTY
        report.append(f"PRICE INFLATED: {price} is > 150% of market avg {market_avg} (-{config.PRICE_TOO_HIGH_PENALTY})")

    # --- 3. SENTIMENT MISMATCH CHECK ---
    # Use pre-computed sentiment_score from main.py (avoids duplicate calculation)
    sentiment_score = product_data.get('sentiment_score', 2.5)
    # Logic: High Stars (4.5+) but Low Sentiment (<2.5 out of 5)
    if product_data['star_rating'] >= 4.5 and sentiment_score < 2.5:
        score -= config.SENTIMENT_MISMATCH_PENALTY
        report.append(f"FAKE REVIEW DETECTED: Website says {product_data['star_rating']} stars, but AI analysis found only {sentiment_score} quality.")

    # --- 4. DARK PATTERN CHECK ---
    # Check the whole page text for urgency words
    page_text_lower = product_data.get('page_text', '').lower()
    dark_patterns_found = 0
    
    for urgency_word in config.URGENCY_KEYWORDS:
        if urgency_word in page_text_lower:
            # We assume 1 instance per word type to avoid double counting same word
            score -= config.DARK_PATTERN_PENALTY_PER_ITEM
            dark_patterns_found += config.DARK_PATTERN_PENALTY_PER_ITEM
            report.append(f"DARK PATTERN: Found '{urgency_word}' (-{config.DARK_PATTERN_PENALTY_PER_ITEM})")
            
    # Cap the dark pattern penalty so it doesn't drain the whole score
    if dark_patterns_found > config.MAX_DARK_PATTERN_PENALTY:
        # Give back points if we deducted too many
        refund = dark_patterns_found - config.MAX_DARK_PATTERN_PENALTY
        score += refund
        report.append(f"NOTE: Dark pattern penalty capped at -{config.MAX_DARK_PATTERN_PENALTY}")

    # --- 5. FAKE TIMER CHECK (Task 5) ---
    # This .get() ensures it won't crash if the key is missing
    if product_data.get('timer_reset_detected', False):
        timer_penalty = 20  # Severe penalty for fake urgency tactics
        score -= timer_penalty
        report.append(f"FAKE URGENCY: Countdown timer resets on refresh (-{timer_penalty})")

    # --- 6. FINAL CLEANUP ---
    # Ensure score stays between 0 and 100
    score = max(0, min(100, score))
    
    # Get the status label (Safe/Danger)
    status_info = config.get_status(score)

    return {
        "final_score": score,
        "status": status_info["status"],
        "color": status_info["color"],
        "breakdown": report
    }

# --- TESTING BLOCK ---
# This allows you to run this file directly to test it
if __name__ == "__main__":
    # Test Case 1: A Scam Product
    fake_product = {
        "title": "iPhone 15 Pro Max First Copy",
        "current_price": 15000,
        "market_avg_price": 140000,
        "star_rating": 5.0,
        "sentiment_score": 1.2,
        "page_text": "Hurry! Sale ending soon. Only 1 left."
    }

    # Test Reviews: Fake positive reviews that don't match the product quality
    fake_reviews = [
        "Amazing product, best ever!",
        "5 stars, highly recommended!",
        "Worst purchase I ever made.",
        "Complete scam, don't buy."
    ]

    result = calculate_trust_score(fake_product, fake_reviews)
    
    print("-" * 30)
    print(f"PRODUCT: {fake_product['title']}")
    print(f"TRUST SCORE: {result['final_score']}/100")
    print(f"STATUS: {result['status']}")
    print("REASONS:")
    for reason in result['breakdown']:
        print(f" - {reason}")
    print("-" * 30)