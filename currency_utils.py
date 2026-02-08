# currency_utils.py
"""
Currency detection and normalization utilities.
Handles multi-currency price comparison for international e-commerce.
"""

import re
from typing import Tuple, Optional
from dataclasses import dataclass


@dataclass
class ParsedPrice:
    """Represents a parsed price with currency info."""
    amount: float
    currency: str           # ISO code: INR, USD, EUR, GBP
    original_string: str
    normalized_inr: float   # Price converted to INR


# Currency detection patterns
CURRENCY_PATTERNS = [
    (r'₹\s*', 'INR'),
    (r'Rs\.?\s*', 'INR'),
    (r'INR\s*', 'INR'),
    (r'\$\s*', 'USD'),
    (r'USD\s*', 'USD'),
    (r'€\s*', 'EUR'),
    (r'EUR\s*', 'EUR'),
    (r'£\s*', 'GBP'),
    (r'GBP\s*', 'GBP'),
    (r'¥\s*', 'JPY'),
    (r'JPY\s*', 'JPY'),
]

# Approximate exchange rates to INR (as of early 2024)
# These are rough estimates for comparison purposes only
EXCHANGE_RATES_TO_INR = {
    'INR': 1.0,
    'USD': 83.0,
    'EUR': 90.0,
    'GBP': 105.0,
    'JPY': 0.56,
    'AED': 22.6,
    'CAD': 61.5,
    'AUD': 54.0,
    'SGD': 62.0,
}

# Domain to currency mapping
DOMAIN_CURRENCY_MAP = {
    # India
    'amazon.in': 'INR',
    'flipkart.com': 'INR',
    'croma.com': 'INR',
    'reliancedigital.in': 'INR',
    'vijaysales.com': 'INR',
    'snapdeal.com': 'INR',
    'myntra.com': 'INR',
    
    # USA
    'amazon.com': 'USD',
    'bestbuy.com': 'USD',
    'walmart.com': 'USD',
    'newegg.com': 'USD',
    'ebay.com': 'USD',
    
    # UK
    'amazon.co.uk': 'GBP',
    'currys.co.uk': 'GBP',
    
    # Europe
    'amazon.de': 'EUR',
    'amazon.fr': 'EUR',
    'amazon.es': 'EUR',
    'amazon.it': 'EUR',
    
    # Japan
    'amazon.co.jp': 'JPY',
}


def detect_currency_from_string(price_string: str) -> str:
    """
    Detect currency from a price string.
    
    Args:
        price_string: e.g., "₹15,000", "$99.99", "€49.99"
    
    Returns:
        Currency code (INR, USD, EUR, etc.) or 'INR' as default
    """
    if not price_string:
        return 'INR'
    
    price_str = str(price_string).strip()
    
    for pattern, currency in CURRENCY_PATTERNS:
        if re.search(pattern, price_str, re.IGNORECASE):
            return currency
    
    return 'INR'  # Default to INR


def detect_currency_from_domain(domain: str) -> str:
    """
    Detect currency based on e-commerce domain.
    
    Args:
        domain: e.g., "amazon.in", "amazon.com"
    
    Returns:
        Currency code (INR, USD, etc.)
    """
    if not domain:
        return 'INR'
    
    domain_lower = domain.lower().strip()
    
    # Check exact match
    if domain_lower in DOMAIN_CURRENCY_MAP:
        return DOMAIN_CURRENCY_MAP[domain_lower]
    
    # Check for partial matches (e.g., "www.amazon.in" -> "amazon.in")
    for known_domain, currency in DOMAIN_CURRENCY_MAP.items():
        if known_domain in domain_lower:
            return currency
    
    # Default based on TLD
    if domain_lower.endswith('.in'):
        return 'INR'
    elif domain_lower.endswith('.com'):
        return 'USD'  # Most .com sites are US-based
    elif domain_lower.endswith('.co.uk'):
        return 'GBP'
    elif domain_lower.endswith('.de') or domain_lower.endswith('.fr'):
        return 'EUR'
    
    return 'INR'  # Default


def convert_to_inr(amount: float, currency: str) -> float:
    """
    Convert a price to INR for comparison.
    
    Args:
        amount: Price amount
        currency: Currency code
    
    Returns:
        Price in INR
    """
    rate = EXCHANGE_RATES_TO_INR.get(currency.upper(), 1.0)
    return amount * rate


def parse_price_with_currency(
    price_input,
    domain: str = None
) -> ParsedPrice:
    """
    Parse a price and detect its currency.
    
    Args:
        price_input: Price as string, int, or float (e.g., "₹15,000", "$99.99", 15000)
        domain: Optional domain to help detect currency
    
    Returns:
        ParsedPrice with amount, currency, and normalized INR value
    """
    original_string = str(price_input) if price_input else "0"
    
    # Handle numeric input
    if isinstance(price_input, (int, float)):
        # If numeric, use domain to detect currency
        currency = detect_currency_from_domain(domain) if domain else 'INR'
        amount = float(price_input)
        return ParsedPrice(
            amount=amount,
            currency=currency,
            original_string=original_string,
            normalized_inr=convert_to_inr(amount, currency)
        )
    
    # Handle string input
    if not price_input:
        return ParsedPrice(
            amount=0.0,
            currency='INR',
            original_string=original_string,
            normalized_inr=0.0
        )
    
    price_str = str(price_input).strip()
    
    # Detect currency from string first, then fall back to domain
    currency = detect_currency_from_string(price_str)
    if currency == 'INR' and domain:
        # If no currency symbol found, check domain
        domain_currency = detect_currency_from_domain(domain)
        if domain_currency != 'INR':
            currency = domain_currency
    
    # Extract numeric value
    # Remove currency symbols, commas, spaces
    cleaned = re.sub(r'[^\d.]', '', price_str)
    
    # Handle multiple decimal points
    if cleaned.count('.') > 1:
        parts = cleaned.split('.')
        cleaned = parts[0] + '.' + ''.join(parts[1:])
    
    try:
        amount = float(cleaned) if cleaned else 0.0
    except ValueError:
        amount = 0.0
    
    return ParsedPrice(
        amount=amount,
        currency=currency,
        original_string=original_string,
        normalized_inr=convert_to_inr(amount, currency)
    )


def format_price_inr(amount: float) -> str:
    """Format a price in Indian Rupee format with commas."""
    if amount >= 10000000:  # 1 crore+
        return f"₹{amount/10000000:.2f} Cr"
    elif amount >= 100000:  # 1 lakh+
        return f"₹{amount/100000:.2f} L"
    else:
        return f"₹{amount:,.0f}"


# --- TESTING ---
if __name__ == "__main__":
    print("=" * 60)
    print("CURRENCY UTILS TEST")
    print("=" * 60)
    
    test_cases = [
        ("₹15,000", "amazon.in"),
        ("$99.99", "amazon.com"),
        ("€49.99", "amazon.de"),
        ("£79.99", "amazon.co.uk"),
        ("15000", "flipkart.com"),
        ("15000", "amazon.com"),  # Same number, different domain
        ("Rs. 1,23,456", "croma.com"),  # Indian format
        (15000, None),  # Numeric without domain
        (99.99, "amazon.com"),  # Numeric with USD domain
    ]
    
    print(f"\n{'Input':<25} {'Domain':<15} {'Currency':<8} {'Amount':<12} {'INR':<12}")
    print("-" * 75)
    
    for price, domain in test_cases:
        result = parse_price_with_currency(price, domain)
        print(f"{str(price):<25} {str(domain):<15} {result.currency:<8} {result.amount:<12,.2f} {result.normalized_inr:<12,.0f}")
    
    print("\n" + "=" * 60)
    print("All tests completed!")
