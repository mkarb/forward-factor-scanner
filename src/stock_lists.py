"""
Stock Lists Module
Provides curated lists of liquid, actively traded stocks for scanning
"""

import yfinance as yf
import pandas as pd
from typing import List, Optional
from datetime import datetime, timedelta


# Precompiled list of highly liquid stocks (updated periodically)
# Top 100 by average daily volume - major indices constituents
TOP_100_LIQUID_STOCKS = [
    # Mega cap tech
    "AAPL", "MSFT", "GOOGL", "AMZN", "NVDA", "META", "TSLA", "AMD", "INTC", "NFLX",

    # Large cap tech
    "CRM", "ORCL", "ADBE", "CSCO", "AVGO", "QCOM", "TXN", "AMAT", "LRCX", "KLAC",
    "MU", "SNPS", "CDNS", "MRVL", "ASML", "TSM", "SHOP", "UBER", "LYFT", "ABNB",

    # Financial
    "JPM", "BAC", "WFC", "C", "GS", "MS", "BLK", "SCHW", "AXP", "V",
    "MA", "PYPL", "SQ", "COIN", "SOFI",

    # Healthcare
    "UNH", "JNJ", "LLY", "ABBV", "MRK", "PFE", "TMO", "ABT", "CVS", "BMY",
    "AMGN", "GILD", "MRNA", "BNTX", "DHR",

    # Consumer
    "WMT", "HD", "MCD", "NKE", "SBUX", "DIS", "CMCSA", "PEP", "KO", "COST",
    "TGT", "LOW", "TJX", "F", "GM",

    # Energy
    "XOM", "CVX", "COP", "SLB", "MPC", "PSX", "VLO", "OXY", "HAL",

    # Industrials
    "BA", "CAT", "GE", "UPS", "HON", "LMT", "RTX", "DE", "UNP",

    # Communication
    "T", "VZ", "TMUS",

    # ETFs (highly liquid)
    "SPY", "QQQ", "IWM", "DIA", "EEM", "GLD", "SLV", "TLT", "HYG", "XLE",
    "XLF", "XLK", "XLV", "XLI", "XLP", "XLY", "XLU", "XLRE", "XLB", "XLC"
]


# Sector-specific lists for targeted scanning
TECH_STOCKS = [
    "AAPL", "MSFT", "GOOGL", "AMZN", "NVDA", "META", "TSLA", "AMD", "INTC", "NFLX",
    "CRM", "ORCL", "ADBE", "CSCO", "AVGO", "QCOM", "TXN", "AMAT", "LRCX", "SHOP"
]

FINANCIAL_STOCKS = [
    "JPM", "BAC", "WFC", "C", "GS", "MS", "BLK", "SCHW", "AXP", "V",
    "MA", "PYPL", "SQ", "COIN", "SOFI"
]

HEALTHCARE_STOCKS = [
    "UNH", "JNJ", "LLY", "ABBV", "MRK", "PFE", "TMO", "ABT", "CVS", "BMY",
    "AMGN", "GILD", "MRNA", "BNTX", "DHR"
]

ENERGY_STOCKS = [
    "XOM", "CVX", "COP", "SLB", "MPC", "PSX", "VLO", "OXY", "HAL", "EOG"
]

MEME_STOCKS = [
    "GME", "AMC", "BBBY", "BB", "NOK", "PLTR", "RIVN", "LCID"
]

MAJOR_ETFS = [
    "SPY", "QQQ", "IWM", "DIA", "EEM", "GLD", "SLV", "TLT", "HYG", "XLE",
    "XLF", "XLK", "XLV", "XLI", "XLP", "XLY", "XLU", "XLRE", "XLB", "XLC"
]


def get_stock_list(list_name: str) -> List[str]:
    """
    Get a predefined stock list

    Args:
        list_name: Name of the list (top100, tech, financial, healthcare, energy, meme, etfs)

    Returns:
        List of ticker symbols
    """
    lists = {
        "top100": TOP_100_LIQUID_STOCKS,
        "tech": TECH_STOCKS,
        "financial": FINANCIAL_STOCKS,
        "healthcare": HEALTHCARE_STOCKS,
        "energy": ENERGY_STOCKS,
        "meme": MEME_STOCKS,
        "etfs": MAJOR_ETFS
    }

    list_name_lower = list_name.lower()
    if list_name_lower not in lists:
        available = ", ".join(lists.keys())
        raise ValueError(f"Unknown list '{list_name}'. Available: {available}")

    return lists[list_name_lower].copy()


def get_high_volume_stocks(min_avg_volume: int = 5_000_000,
                           max_stocks: int = 100,
                           source_list: Optional[List[str]] = None) -> List[str]:
    """
    Fetch stocks with high average volume (dynamic)

    WARNING: This makes API calls for each ticker and can be slow.
    Recommended to use precompiled lists instead.

    Args:
        min_avg_volume: Minimum average daily volume
        max_stocks: Maximum number of stocks to return
        source_list: List of tickers to filter (default: TOP_100_LIQUID_STOCKS)

    Returns:
        List of ticker symbols sorted by volume
    """
    if source_list is None:
        source_list = TOP_100_LIQUID_STOCKS

    print(f"Fetching volume data for {len(source_list)} stocks...")

    volume_data = []
    for ticker in source_list:
        try:
            stock = yf.Ticker(ticker)
            info = stock.info
            avg_volume = info.get('averageVolume', 0) or info.get('averageVolume10days', 0)

            if avg_volume >= min_avg_volume:
                volume_data.append((ticker, avg_volume))
        except Exception as e:
            print(f"  Skipping {ticker}: {e}")
            continue

    # Sort by volume descending
    volume_data.sort(key=lambda x: -x[1])

    # Return top N
    top_stocks = [t[0] for t in volume_data[:max_stocks]]

    print(f"Found {len(top_stocks)} stocks with volume >= {min_avg_volume:,}")
    return top_stocks


def get_sp500_tickers() -> List[str]:
    """
    Fetch current S&P 500 constituents from Wikipedia

    Returns:
        List of S&P 500 ticker symbols
    """
    try:
        url = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
        tables = pd.read_html(url)
        sp500_table = tables[0]
        tickers = sp500_table['Symbol'].tolist()

        # Clean up tickers (remove dots for class shares)
        tickers = [t.replace('.', '-') for t in tickers]

        return tickers
    except Exception as e:
        print(f"Failed to fetch S&P 500 list: {e}")
        print("Falling back to TOP_100_LIQUID_STOCKS")
        return TOP_100_LIQUID_STOCKS


def filter_by_options_availability(tickers: List[str]) -> List[str]:
    """
    Filter tickers to only those with options available

    Args:
        tickers: List of ticker symbols to check

    Returns:
        Filtered list with only optionable stocks
    """
    print(f"Checking options availability for {len(tickers)} stocks...")

    optionable = []
    for ticker in tickers:
        try:
            stock = yf.Ticker(ticker)
            if stock.options and len(stock.options) > 0:
                optionable.append(ticker)
        except Exception:
            continue

    print(f"Found {len(optionable)} stocks with options")
    return optionable


def get_stocks_by_criteria(
    min_volume: int = 5_000_000,
    min_price: float = 10.0,
    max_price: float = 1000.0,
    require_options: bool = True,
    max_stocks: int = 100
) -> List[str]:
    """
    Get stocks filtered by multiple criteria

    Args:
        min_volume: Minimum average daily volume
        min_price: Minimum stock price
        max_price: Maximum stock price
        require_options: Only include stocks with options
        max_stocks: Maximum number to return

    Returns:
        Filtered list of tickers
    """
    candidates = TOP_100_LIQUID_STOCKS.copy()

    print(f"Filtering {len(candidates)} stocks by criteria...")
    filtered = []

    for ticker in candidates:
        try:
            stock = yf.Ticker(ticker)
            info = stock.info

            # Check volume
            avg_volume = info.get('averageVolume', 0) or info.get('averageVolume10days', 0)
            if avg_volume < min_volume:
                continue

            # Check price
            price = info.get('regularMarketPrice') or info.get('previousClose', 0)
            if price < min_price or price > max_price:
                continue

            # Check options
            if require_options:
                if not stock.options or len(stock.options) == 0:
                    continue

            filtered.append(ticker)

            if len(filtered) >= max_stocks:
                break

        except Exception:
            continue

    print(f"Found {len(filtered)} stocks matching criteria")
    return filtered


# Quick reference
def list_available_lists():
    """Print all available predefined lists"""
    print("\nAvailable Stock Lists:")
    print("  top100      - Top 100 most liquid stocks (default)")
    print("  tech        - Technology sector")
    print("  financial   - Financial sector")
    print("  healthcare  - Healthcare sector")
    print("  energy      - Energy sector")
    print("  meme        - High volatility 'meme' stocks")
    print("  etfs        - Major ETFs")
    print("\nUsage:")
    print("  python src/scanner.py --list top100")
    print("  python src/scanner.py --list tech --threshold 0.15")
