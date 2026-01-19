# sentiment_analyzer.py
import nltk
from nltk.sentiment import SentimentIntensityAnalyzer

# 1. SETUP: Download the brain (Lexicon)
# We put this in a try-block so it doesn't crash if already downloaded
try:
    nltk.data.find('sentiment/vader_lexicon.zip')
except LookupError:
    nltk.download('vader_lexicon')

def analyze_review_sentiment(reviews_list):
    """
    Input: A list of review strings.
    Example: ["Great phone!", "Battery is terrible.", "Okay for the price."]
    
    Output: A score from 0.0 to 5.0 (to match Star Ratings)
    """
    
    if not reviews_list:
        return 2.5 # Neutral score if no reviews found

    sia = SentimentIntensityAnalyzer()
    total_compound_score = 0
    
    for review in reviews_list:
        # get_sentiment returns a dict: {'neg': 0.0, 'neu': 0.5, 'pos': 0.5, 'compound': 0.9}
        scores = sia.polarity_scores(review)
        total_compound_score += scores['compound']
    
    # Calculate Average Compound Score (-1.0 to +1.0)
    avg_score = total_compound_score / len(reviews_list)
    
    # CONVERSION LOGIC:
    # We need to convert the VADER score (-1 to 1) into a Star Rating (0 to 5)
    # So we can compare it with the website's star rating.
    # Formula: ((Score + 1) / 2) * 5
    
    normalized_rating = ((avg_score + 1) / 2) * 5
    
    return round(normalized_rating, 2)

# --- TESTING BLOCK ---
if __name__ == "__main__":
    # Test Case: High Rating (5 Stars) but Bad Reviews
    fake_bot_reviews = [
        "Worst product ever.",
        "Do not buy, absolute waste of money.",
        "Broken on arrival.",
        "The seller is a scammer."
    ]
    
    calculated_stars = analyze_review_sentiment(fake_bot_reviews)
    
    print(f"ACTUAL REVIEWS SAYS: {calculated_stars} / 5.0")
    print("If the Website says '5 Stars', we have a SCAM.")