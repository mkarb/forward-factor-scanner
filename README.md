# Forward Factor Scanner

A Python tool to identify **volatility term structure opportunities** in options markets using the Forward Factor metric with comprehensive validation.

## What It Does

1. **Pulls option data** via `yfinance` (free, no API key required)
2. **Calculates Forward Factor** using variance-additivity formula
3. **Validates opportunities** with 7 confirmation indicators
4. **Outputs scored recommendations** with clear pass/fail criteria

## The Forward Factor Formula

The Forward Factor measures whether near-term implied volatility is overpriced relative to the forward volatility implied by the term structure:

```
Forward IV: σ(T1→T2) = √[(T2·σ²₂ - T1·σ²₁) / (T2 - T1)]

Forward Factor: FF = (σ_front - σ_forward) / σ_forward
```

**Signal**: FF > 20% suggests front-month vol is elevated relative to forward vol — potential calendar spread opportunity.

## Validation Indicators

The scanner validates each signal with 7 indicators:

| # | Indicator | What It Checks | Pass Criteria |
|---|-----------|----------------|---------------|
| 1 | **Earnings Flag** | Is earnings driving the vol? | No earnings in [0, T1] or (T1, T2] |
| 2 | **IV Rank** | Where is IV vs. last year? | IV Rank > 50% |
| 3 | **IV/HV Ratio** | Is IV rich vs. realized? | Ratio > 1.2x |
| 4 | **Term Structure** | Backwardation or contango? | Backwardation = stronger signal |
| 5 | **Event Calendar** | FOMC, CPI, dividends? | No major events in window |
| 6 | **Liquidity** | Can you actually trade it? | Bid-ask spread < 5% |
| 7 | **Skew** | Unusual put/call demand? | No extreme skew |

**Scoring**: 5-7 = Strong | 4 = Moderate | <4 = Avoid

## Installation

```bash
# Clone the repo
git clone https://github.com/YOUR_USERNAME/forward-factor-scanner.git
cd forward-factor-scanner

# Install dependencies
pip install -r requirements.txt
```

## Usage

### Basic Scan

```bash
# Single ticker
python src/scanner.py --tickers AAPL

# Multiple tickers
python src/scanner.py --tickers AAPL,TSLA,NVDA,SNOW

# Scan top 100 most liquid stocks
python src/scanner.py --list top100

# Scan by sector
python src/scanner.py --list tech
python src/scanner.py --list financial
python src/scanner.py --list healthcare
python src/scanner.py --list energy

# Scan ETFs
python src/scanner.py --list etfs

# Show all available lists
python src/scanner.py --show-lists

# Custom timeframe (45/90 DTE instead of 30/60)
python src/scanner.py --list top100 --t1 45 --t2 90

# Lower threshold (15% instead of 20%)
python src/scanner.py --list tech --threshold 0.15
```

### Watchlist File

```bash
# Create watchlist.txt with one ticker per line
echo -e "AAPL\nTSLA\nNVDA\nAMD\nSNOW" > watchlist.txt

# Scan from file
python src/scanner.py --file watchlist.txt
```

### Continuous Monitoring

```bash
# Poll every 5 minutes
python src/scanner.py --tickers AAPL,TSLA --interval 300
```

### With Config File

```bash
python src/scanner.py --tickers AAPL --config configs/default.json
```

## Example Output

```
──────────────────────────────────────────────────────────
Scanning: SNOW
──────────────────────────────────────────────────────────
  ✓ Spot: $277.69
  ✓ Found 12 expirations
  ✓ Front: 2024-02-16 (32 DTE) IV=55.9%
  ✓ Back:  2024-03-15 (60 DTE) IV=50.2%

SNOW @ $277.69
├── Front: 55.9% IV (32 DTE) - 2024-02-16
├── Back:  50.2% IV (60 DTE) - 2024-03-15
├── Forward IV: 44.1%
├── Forward Factor: +26.7% (threshold: 20%)
├── Term Structure: BACKWARDATION
└── Status: ✓ SIGNAL

============================================================
VALIDATION: SNOW
============================================================

SCORE: 5/7 (Grade: B) → Moderate

┌─ 1. Earnings ✗
│  ⚠️ Earnings IN forward window
│
├─ 2. IV Rank ✓
│  Rank: 68.2% | IV elevated - favorable for premium selling
│
├─ 3. Vol Premium ✓
│  IV/HV(20d): 1.34x | IV rich - favorable risk premium
│
├─ 4. Term Structure ✓
│  Shape: Backwardation
│
├─ 5. Events ✓
│  ✓ No major events in window
│
├─ 6. Liquidity ✓
│  Avg Spread: 3.2% (Grade: B)
│
└─ 7. Skew ✗
   Put skew elevated - hedging demand

⚠️ WARNINGS:
   • ⚠️ Earnings IN forward window
   • Put skew elevated - hedging demand
```

## Project Structure

```
forward-factor-scanner/
├── src/
│   ├── __init__.py
│   ├── scanner.py          # Main entry point
│   ├── data_fetcher.py     # yfinance data retrieval
│   ├── forward_factor.py   # FF calculation
│   └── validators.py       # All 7 validation indicators
├── configs/
│   └── default.json        # Default configuration
├── output/                  # Scan results (CSV/JSON)
├── tests/
├── requirements.txt
└── README.md
```

## Stock Lists

The scanner includes predefined lists of highly liquid, actively traded stocks:

| List Name | Description | Count |
|-----------|-------------|-------|
| `top100` | Top 100 most liquid stocks across all sectors | 100+ |
| `tech` | Technology sector (AAPL, MSFT, NVDA, etc.) | 20 |
| `financial` | Financial sector (JPM, BAC, V, MA, etc.) | 15 |
| `healthcare` | Healthcare sector (UNH, JNJ, LLY, etc.) | 15 |
| `energy` | Energy sector (XOM, CVX, COP, etc.) | 10 |
| `meme` | High volatility "meme" stocks (GME, AMC, etc.) | 8 |
| `etfs` | Major ETFs (SPY, QQQ, IWM, etc.) | 20 |

**Why use stock lists?**
- Ensures sufficient liquidity for trading
- Stocks with active options markets
- Regularly updated constituents
- Saves time vs. manual ticker selection

**Example usage:**
```bash
# Scan all tech stocks for opportunities
python src/scanner.py --list tech --threshold 0.15

# Combine with other filters
python src/scanner.py --list top100 --t1 30 --t2 90
```

## Configuration

Edit `configs/default.json` to customize:

```json
{
  "t1_dte": 30,
  "t2_dte": 60,
  "ff_threshold": 0.20,
  "validation": {
    "iv_rank_threshold": 50,
    "iv_hv_ratio_threshold": 1.2,
    "max_spread_pct": 5.0,
    "min_score_for_trade": 5
  }
}
```

## Trading Strategy Context

When FF > 20% with high validation score:

**Calendar Spread**: Sell front-month, buy back-month at same strike
- Profits from front vol collapsing faster than back vol
- Defined risk, theta positive

**Diagonal Spread**: Sell front-month, buy back-month at different strike
- Adds directional bias
- Can be more capital efficient

**Key Risks**:
- Earnings can justify elevated front vol (validator #1 catches this)
- Gap moves hurt calendar spreads
- Early assignment on short leg

## Limitations

- **IV Source**: yfinance provides `impliedVolatility` but not historical IV, so IV Rank uses HV as a proxy
- **No Greeks**: yfinance doesn't provide Greeks, so delta filtering is approximate
- **Delayed Data**: yfinance data may be delayed 15-20 minutes
- **No Execution**: This is analysis only, not connected to any broker

## Roadmap

- [ ] Add visualization module (term structure plots)
- [ ] Webhook alerts (TradingView, Discord, Telegram)
- [ ] Historical backtesting
- [ ] Greeks-based filtering with proper delta calculation
- [ ] Support for other data sources (IBKR, Tradier)

## License

MIT

## Disclaimer

This tool is for educational and research purposes only. Options trading involves significant risk of loss. Always do your own research and consult with a financial advisor before making trading decisions.
