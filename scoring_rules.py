# scoring_rules.py

class TrustScoreConfig:
    # 1. BASELINE
    STARTING_SCORE = 100
    
    # 2. PRICE RULES
    # If price is lower than (Market Price * 0.5)
    PRICE_TOO_LOW_THRESHOLD = 0.5 
    PRICE_TOO_LOW_PENALTY = 40
    
    # If price is higher than (Market Price * 1.5)
    PRICE_TOO_HIGH_THRESHOLD = 1.5
    PRICE_TOO_HIGH_PENALTY = 20

    # 3. SENTIMENT RULES
    # If Star Rating is High (4.5+) but calculated sentiment is Low (<2.5)
    SENTIMENT_MISMATCH_PENALTY = 30

    # 4. KEYWORD RULES (The "Instant Kill" list)
    RESTRICTED_KEYWORDS = [
        "first copy",
        "replica",
        "clone",
        "1st copy",
        "looks like",
        "compatible with"
    ]
    KEYWORD_PENALTY = 50

    # 5. DARK PATTERN RULES
    URGENCY_KEYWORDS = [
        "hurry",
        "ending soon",
        "only a few left",
        "fast selling",
        "deal expires"
    ]
    DARK_PATTERN_PENALTY_PER_ITEM = 10
    MAX_DARK_PATTERN_PENALTY = 30

    @staticmethod
    def get_status(final_score):
        """Returns the Color and Label for Role B to display"""
        if final_score >= 80:
            return {"status": "SAFE", "color": "GREEN"}
        elif final_score >= 50:
            return {"status": "CAUTION", "color": "YELLOW"}
        else:
            return {"status": "DANGER", "color": "RED"}