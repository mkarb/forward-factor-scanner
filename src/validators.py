"""
Validators Module
All 7 validation indicators to confirm Forward Factor opportunities
"""

import numpy as np
import pandas as pd
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Tuple
from dataclasses import dataclass, field
import yfinance as yf


@dataclass
class EarningsFlag:
    """Earnings validation result"""
    has_earnings_before_front: bool  # Earnings in [0, T1]
    has_earnings_in_forward: bool    # Earnings in (T1, T2]
    next_earnings_date: Optional[datetime]
    days_to_earnings: Optional[int]
    is_valid: bool  # True if NO earnings contamination
    warning: str


@dataclass
class IVRankResult:
    """IV Rank/Percentile result"""
    current_iv: float
    iv_high_52w: float
    iv_low_52w: float
    iv_rank: float        # 0-100, where in range
    iv_percentile: float  # 0-100, % of days below current
    is_elevated: bool     # > 50%
    interpretation: str


@dataclass
class VolatilityPremiumResult:
    """IV vs HV comparison"""
    current_iv: float
    hv_20d: float
    hv_30d: float
    hv_60d: float
    iv_hv_ratio_20d: float
    iv_hv_ratio_30d: float
    is_rich: bool  # IV/HV > 1.2
    interpretation: str


@dataclass
class TermStructureResult:
    """Term structure analysis"""
    expirations: List[str]
    ivs: List[float]
    dtes: List[int]
    is_backwardation: bool
    is_contango: bool
    slope: float  # Average slope
    shape: str    # "Backwardation", "Contango", "Flat", "Kinked"


@dataclass
class EventCalendarResult:
    """Non-earnings events"""
    has_fomc_in_window: bool
    has_cpi_in_window: bool
    has_ex_dividend: bool
    has_other_events: bool
    events: List[Dict]
    is_clean: bool  # No major events
    warning: str


@dataclass
class LiquidityResult:
    """Liquidity quality check"""
    front_bid_ask_pct: float
    back_bid_ask_pct: float
    front_volume: int
    back_volume: int
    front_oi: int
    back_oi: int
    avg_spread_pct: float
    is_liquid: bool  # Spread < 5%
    grade: str  # A/B/C/D/F


@dataclass
class SkewResult:
    """Volatility skew analysis"""
    put_skew_25d: float   # 25 delta put IV - ATM IV
    call_skew_25d: float  # 25 delta call IV - ATM IV
    skew_ratio: float     # Put skew / Call skew
    is_put_heavy: bool    # Elevated put demand
    is_call_heavy: bool   # Elevated call demand
    interpretation: str


@dataclass
class ValidationResult:
    """Combined validation result with scoring"""
    ticker: str
    
    # Individual validations
    earnings: EarningsFlag
    iv_rank: IVRankResult
    vol_premium: VolatilityPremiumResult
    term_structure: TermStructureResult
    events: EventCalendarResult
    liquidity: LiquidityResult
    skew: SkewResult
    
    # Scoring
    score: int           # 0-7
    max_score: int       # 7
    grade: str           # A/B/C/D/F
    recommendation: str  # "Strong", "Moderate", "Weak", "Avoid"
    warnings: List[str]


# =============================================================================
# 1. EARNINGS FLAGS
# =============================================================================

def check_earnings(earnings_dates: List[datetime],
                   front_dte: int, back_dte: int) -> EarningsFlag:
    """
    Check if earnings fall within the trade window

    Args:
        earnings_dates: List of upcoming earnings dates
        front_dte: Front expiration DTE
        back_dte: Back expiration DTE

    Returns:
        EarningsFlag result
    """
    now = datetime.now()
    front_date = now + timedelta(days=front_dte)
    back_date = now + timedelta(days=back_dte)

    has_before_front = False
    has_in_forward = False
    next_earnings = None
    days_to_earnings = None

    for earn_date in sorted(earnings_dates):
        # Strip timezone info for comparison
        earn_date_naive = earn_date.replace(tzinfo=None) if hasattr(earn_date, 'tzinfo') and earn_date.tzinfo else earn_date
        if earn_date_naive < now:
            continue
            
        if next_earnings is None:
            next_earnings = earn_date_naive
            days_to_earnings = (earn_date_naive - now).days

        # Check if in [0, T1]
        if now <= earn_date_naive <= front_date:
            has_before_front = True

        # Check if in (T1, T2]
        if front_date < earn_date_naive <= back_date:
            has_in_forward = True
    
    # Generate warning
    warnings = []
    if has_before_front:
        warnings.append(f"[!] Earnings BEFORE front expiry ({days_to_earnings}d)")
    if has_in_forward:
        warnings.append(f"[!] Earnings IN forward window")

    is_valid = not (has_before_front or has_in_forward)
    warning = " | ".join(warnings) if warnings else "[+] No earnings in window"
    
    return EarningsFlag(
        has_earnings_before_front=has_before_front,
        has_earnings_in_forward=has_in_forward,
        next_earnings_date=next_earnings,
        days_to_earnings=days_to_earnings,
        is_valid=is_valid,
        warning=warning
    )


# =============================================================================
# 2. IV RANK / PERCENTILE
# =============================================================================

def calculate_iv_rank(historical_prices: pd.DataFrame, 
                      current_iv: float,
                      lookback_days: int = 252) -> IVRankResult:
    """
    Calculate IV Rank and Percentile
    
    Uses realized volatility as proxy for historical IV
    (True IV history requires paid data)
    
    Args:
        historical_prices: DataFrame with 'Close' prices
        current_iv: Current ATM IV
        lookback_days: Lookback period (default 1 year)
        
    Returns:
        IVRankResult
    """
    if historical_prices.empty or len(historical_prices) < 30:
        return IVRankResult(
            current_iv=current_iv,
            iv_high_52w=current_iv,
            iv_low_52w=current_iv,
            iv_rank=50.0,
            iv_percentile=50.0,
            is_elevated=False,
            interpretation="Insufficient data"
        )
    
    # Calculate rolling 20-day realized vol as IV proxy
    prices = historical_prices['Close'].tail(lookback_days)
    returns = np.log(prices / prices.shift(1)).dropna()
    
    # Rolling 20-day HV (annualized)
    rolling_hv = returns.rolling(window=20).std() * np.sqrt(252)
    rolling_hv = rolling_hv.dropna()
    
    if len(rolling_hv) < 10:
        return IVRankResult(
            current_iv=current_iv,
            iv_high_52w=current_iv,
            iv_low_52w=current_iv,
            iv_rank=50.0,
            iv_percentile=50.0,
            is_elevated=False,
            interpretation="Insufficient data"
        )
    
    hv_high = rolling_hv.max()
    hv_low = rolling_hv.min()
    
    # IV Rank: where current IV falls in the HV range
    if hv_high == hv_low:
        iv_rank = 50.0
    else:
        iv_rank = (current_iv - hv_low) / (hv_high - hv_low) * 100
        iv_rank = max(0, min(100, iv_rank))  # Clamp
    
    # IV Percentile: % of days with HV below current IV
    iv_percentile = (rolling_hv < current_iv).sum() / len(rolling_hv) * 100
    
    is_elevated = iv_rank > 50
    
    # Interpretation
    if iv_rank > 75:
        interp = "IV very high - strong short vol environment"
    elif iv_rank > 50:
        interp = "IV elevated - favorable for premium selling"
    elif iv_rank > 25:
        interp = "IV moderate - neutral"
    else:
        interp = "IV low - FF signal may be noise"
    
    return IVRankResult(
        current_iv=current_iv,
        iv_high_52w=hv_high,
        iv_low_52w=hv_low,
        iv_rank=iv_rank,
        iv_percentile=iv_percentile,
        is_elevated=is_elevated,
        interpretation=interp
    )


# =============================================================================
# 3. VOLATILITY PREMIUM (IV/HV RATIO)
# =============================================================================

def calculate_vol_premium(historical_prices: pd.DataFrame,
                          current_iv: float) -> VolatilityPremiumResult:
    """
    Calculate IV/HV ratio across multiple windows
    
    Args:
        historical_prices: DataFrame with 'Close' prices
        current_iv: Current ATM IV
        
    Returns:
        VolatilityPremiumResult
    """
    if historical_prices.empty or len(historical_prices) < 60:
        return VolatilityPremiumResult(
            current_iv=current_iv,
            hv_20d=current_iv,
            hv_30d=current_iv,
            hv_60d=current_iv,
            iv_hv_ratio_20d=1.0,
            iv_hv_ratio_30d=1.0,
            is_rich=False,
            interpretation="Insufficient data"
        )
    
    prices = historical_prices['Close']
    returns = np.log(prices / prices.shift(1)).dropna()
    
    # Calculate HV for different windows
    hv_20d = returns.tail(20).std() * np.sqrt(252)
    hv_30d = returns.tail(30).std() * np.sqrt(252)
    hv_60d = returns.tail(60).std() * np.sqrt(252)
    
    # IV/HV ratios
    ratio_20d = current_iv / hv_20d if hv_20d > 0 else 1.0
    ratio_30d = current_iv / hv_30d if hv_30d > 0 else 1.0
    
    # Is IV rich? (> 1.2x HV)
    is_rich = ratio_20d > 1.2
    
    # Interpretation
    if ratio_20d > 1.5:
        interp = "IV very rich vs realized - strong premium"
    elif ratio_20d > 1.2:
        interp = "IV rich - favorable risk premium"
    elif ratio_20d > 0.9:
        interp = "IV fairly priced"
    else:
        interp = "IV cheap vs realized - caution"
    
    return VolatilityPremiumResult(
        current_iv=current_iv,
        hv_20d=hv_20d,
        hv_30d=hv_30d,
        hv_60d=hv_60d,
        iv_hv_ratio_20d=ratio_20d,
        iv_hv_ratio_30d=ratio_30d,
        is_rich=is_rich,
        interpretation=interp
    )


# =============================================================================
# 4. TERM STRUCTURE
# =============================================================================

def analyze_term_structure(option_chains: Dict,
                           front_iv: float, front_dte: int,
                           back_iv: float, back_dte: int) -> TermStructureResult:
    """
    Analyze the full term structure
    
    Args:
        option_chains: Dict of OptionChainData by expiration
        front_iv: Front tenor IV
        front_dte: Front DTE
        back_iv: Back tenor IV
        back_dte: Back DTE
        
    Returns:
        TermStructureResult
    """
    # Collect all available points
    expirations = []
    ivs = []
    dtes = []
    
    for exp, chain in sorted(option_chains.items()):
        if hasattr(chain, 'atm_iv') and not np.isnan(chain.atm_iv):
            expirations.append(exp)
            ivs.append(chain.atm_iv)
            dtes.append(chain.dte)
    
    # Basic check with front/back
    is_backwardation = front_iv > back_iv
    is_contango = back_iv > front_iv
    
    # Calculate slope
    if len(dtes) >= 2:
        slope = (ivs[-1] - ivs[0]) / (dtes[-1] - dtes[0]) if dtes[-1] != dtes[0] else 0
    else:
        slope = (back_iv - front_iv) / (back_dte - front_dte) if back_dte != front_dte else 0
    
    # Determine shape
    if is_backwardation:
        shape = "Backwardation"
    elif abs(slope) < 0.001:
        shape = "Flat"
    else:
        shape = "Contango"
    
    # Check for kinks (non-monotonic)
    if len(ivs) >= 3:
        diffs = np.diff(ivs)
        if np.any(diffs > 0) and np.any(diffs < 0):
            shape = "Kinked"
    
    return TermStructureResult(
        expirations=expirations,
        ivs=ivs,
        dtes=dtes,
        is_backwardation=is_backwardation,
        is_contango=is_contango,
        slope=slope * 100,  # As percentage per day
        shape=shape
    )


# =============================================================================
# 5. EVENT CALENDAR
# =============================================================================

# Static macro event dates (update periodically)
FOMC_DATES_2024_2025 = [
    # 2024
    datetime(2024, 1, 31), datetime(2024, 3, 20), datetime(2024, 5, 1),
    datetime(2024, 6, 12), datetime(2024, 7, 31), datetime(2024, 9, 18),
    datetime(2024, 11, 7), datetime(2024, 12, 18),
    # 2025
    datetime(2025, 1, 29), datetime(2025, 3, 19), datetime(2025, 5, 7),
    datetime(2025, 6, 18), datetime(2025, 7, 30), datetime(2025, 9, 17),
    datetime(2025, 11, 5), datetime(2025, 12, 17),
]

# CPI release dates (approximate - usually ~12th of month)
def get_cpi_dates(start: datetime, end: datetime) -> List[datetime]:
    """Generate approximate CPI release dates"""
    dates = []
    current = start.replace(day=12)
    while current <= end:
        dates.append(current)
        if current.month == 12:
            current = current.replace(year=current.year + 1, month=1)
        else:
            current = current.replace(month=current.month + 1)
    return dates


def check_event_calendar(front_dte: int, back_dte: int,
                         dividend_dates: List[datetime]) -> EventCalendarResult:
    """
    Check for macro events in the trade window
    
    Args:
        front_dte: Front expiration DTE
        back_dte: Back expiration DTE
        dividend_dates: Ex-dividend dates
        
    Returns:
        EventCalendarResult
    """
    now = datetime.now()
    front_date = now + timedelta(days=front_dte)
    back_date = now + timedelta(days=back_dte)
    
    events = []
    has_fomc = False
    has_cpi = False
    has_dividend = False
    
    # Check FOMC
    for fomc in FOMC_DATES_2024_2025:
        if now <= fomc <= back_date:
            has_fomc = True
            events.append({
                'type': 'FOMC',
                'date': fomc,
                'in_forward': fomc > front_date
            })
    
    # Check CPI
    cpi_dates = get_cpi_dates(now, back_date)
    for cpi in cpi_dates:
        if now <= cpi <= back_date:
            has_cpi = True
            events.append({
                'type': 'CPI',
                'date': cpi,
                'in_forward': cpi > front_date
            })
    
    # Check dividends
    for div_date in dividend_dates:
        # Strip timezone info for comparison
        div_date_naive = div_date.replace(tzinfo=None) if hasattr(div_date, 'tzinfo') and div_date.tzinfo else div_date
        if now <= div_date_naive <= back_date:
            has_dividend = True
            events.append({
                'type': 'Ex-Dividend',
                'date': div_date_naive,
                'in_forward': div_date_naive > front_date
            })
    
    is_clean = not (has_fomc or has_cpi or has_dividend)
    
    # Generate warning
    if is_clean:
        warning = "[+] No major events in window"
    else:
        event_strs = [f"{e['type']} ({e['date'].strftime('%m/%d')})" for e in events[:3]]
        warning = "[!] Events: " + ", ".join(event_strs)
    
    return EventCalendarResult(
        has_fomc_in_window=has_fomc,
        has_cpi_in_window=has_cpi,
        has_ex_dividend=has_dividend,
        has_other_events=False,
        events=events,
        is_clean=is_clean,
        warning=warning
    )


# =============================================================================
# 6. LIQUIDITY QUALITY
# =============================================================================

def check_liquidity(front_chain, back_chain,
                    max_spread_pct: float = 5.0) -> LiquidityResult:
    """
    Evaluate liquidity quality
    
    Args:
        front_chain: OptionChainData for front expiration
        back_chain: OptionChainData for back expiration
        max_spread_pct: Maximum acceptable spread (default 5%)
        
    Returns:
        LiquidityResult
    """
    front_spread = front_chain.bid_ask_spread_pct if front_chain else np.nan
    back_spread = back_chain.bid_ask_spread_pct if back_chain else np.nan
    
    front_vol = front_chain.total_volume if front_chain else 0
    back_vol = back_chain.total_volume if back_chain else 0
    
    front_oi = front_chain.total_oi if front_chain else 0
    back_oi = back_chain.total_oi if back_chain else 0
    
    # Average spread
    spreads = [s for s in [front_spread, back_spread] if not np.isnan(s)]
    avg_spread = np.mean(spreads) if spreads else np.nan
    
    # Is liquid?
    is_liquid = avg_spread < max_spread_pct if not np.isnan(avg_spread) else False
    
    # Grade
    if np.isnan(avg_spread):
        grade = "F"
    elif avg_spread < 2:
        grade = "A"
    elif avg_spread < 5:
        grade = "B"
    elif avg_spread < 10:
        grade = "C"
    elif avg_spread < 20:
        grade = "D"
    else:
        grade = "F"
    
    return LiquidityResult(
        front_bid_ask_pct=front_spread,
        back_bid_ask_pct=back_spread,
        front_volume=front_vol,
        back_volume=back_vol,
        front_oi=front_oi,
        back_oi=back_oi,
        avg_spread_pct=avg_spread,
        is_liquid=is_liquid,
        grade=grade
    )


# =============================================================================
# 7. SKEW CHECK
# =============================================================================

def analyze_skew(calls: pd.DataFrame, puts: pd.DataFrame,
                 spot_price: float, atm_iv: float) -> SkewResult:
    """
    Analyze volatility skew
    
    Looks at ~25 delta options vs ATM
    
    Args:
        calls: Call option chain
        puts: Put option chain
        spot_price: Current stock price
        atm_iv: ATM implied volatility
        
    Returns:
        SkewResult
    """
    if calls.empty or puts.empty or np.isnan(atm_iv):
        return SkewResult(
            put_skew_25d=0,
            call_skew_25d=0,
            skew_ratio=1.0,
            is_put_heavy=False,
            is_call_heavy=False,
            interpretation="Insufficient data"
        )
    
    # Find ~25 delta strikes (roughly 5-10% OTM)
    otm_put_strike = spot_price * 0.93  # ~7% OTM put
    otm_call_strike = spot_price * 1.07  # ~7% OTM call
    
    # Get OTM put IV
    otm_puts = puts[puts['strike'] <= otm_put_strike]
    if not otm_puts.empty:
        put_25d_iv = otm_puts['impliedVolatility'].iloc[-1]  # Highest strike among OTM puts
    else:
        put_25d_iv = atm_iv
    
    # Get OTM call IV
    otm_calls = calls[calls['strike'] >= otm_call_strike]
    if not otm_calls.empty:
        call_25d_iv = otm_calls['impliedVolatility'].iloc[0]  # Lowest strike among OTM calls
    else:
        call_25d_iv = atm_iv
    
    # Calculate skew
    put_skew = (put_25d_iv - atm_iv) * 100  # In vol points
    call_skew = (call_25d_iv - atm_iv) * 100
    
    # Skew ratio
    if call_skew != 0:
        skew_ratio = put_skew / call_skew
    else:
        skew_ratio = 1.0 if put_skew == 0 else float('inf')
    
    # Interpretation
    is_put_heavy = put_skew > 3  # >3 vol points
    is_call_heavy = call_skew > 3
    
    if is_put_heavy and not is_call_heavy:
        interp = "Put skew elevated - hedging demand"
    elif is_call_heavy and not is_put_heavy:
        interp = "Call skew elevated - upside speculation"
    elif is_put_heavy and is_call_heavy:
        interp = "Both wings elevated - event uncertainty"
    else:
        interp = "Skew normal"
    
    return SkewResult(
        put_skew_25d=put_skew,
        call_skew_25d=call_skew,
        skew_ratio=skew_ratio,
        is_put_heavy=is_put_heavy,
        is_call_heavy=is_call_heavy,
        interpretation=interp
    )


# =============================================================================
# COMBINED VALIDATION
# =============================================================================

def run_all_validations(ticker_data, front_chain, back_chain,
                        front_dte: int, back_dte: int) -> ValidationResult:
    """
    Run all 7 validations and compute score
    
    Args:
        ticker_data: TickerData object
        front_chain: Front expiration OptionChainData
        back_chain: Back expiration OptionChainData
        front_dte: Front DTE
        back_dte: Back DTE
        
    Returns:
        ValidationResult with score and recommendation
    """
    current_iv = front_chain.atm_iv if front_chain else 0.30
    
    # 1. Earnings
    earnings = check_earnings(
        ticker_data.earnings_dates, 
        front_dte, 
        back_dte
    )
    
    # 2. IV Rank
    iv_rank = calculate_iv_rank(
        ticker_data.historical_prices,
        current_iv
    )
    
    # 3. Vol Premium
    vol_premium = calculate_vol_premium(
        ticker_data.historical_prices,
        current_iv
    )
    
    # 4. Term Structure
    term_structure = analyze_term_structure(
        ticker_data.option_chains,
        front_chain.atm_iv if front_chain else 0,
        front_dte,
        back_chain.atm_iv if back_chain else 0,
        back_dte
    )
    
    # 5. Events
    events = check_event_calendar(
        front_dte,
        back_dte,
        ticker_data.dividend_dates
    )
    
    # 6. Liquidity
    liquidity = check_liquidity(front_chain, back_chain)
    
    # 7. Skew
    skew = analyze_skew(
        front_chain.calls if front_chain else pd.DataFrame(),
        front_chain.puts if front_chain else pd.DataFrame(),
        ticker_data.spot_price,
        front_chain.atm_iv if front_chain else 0
    )
    
    # Calculate score
    score = 0
    warnings = []
    
    # +1 if no earnings contamination
    if earnings.is_valid:
        score += 1
    else:
        warnings.append(earnings.warning)
    
    # +1 if IV rank > 50%
    if iv_rank.is_elevated:
        score += 1
    else:
        warnings.append("IV rank below 50%")
    
    # +1 if IV/HV > 1.2
    if vol_premium.is_rich:
        score += 1
    else:
        warnings.append("IV not rich vs HV")
    
    # +1 if backwardation (strong signal)
    if term_structure.is_backwardation:
        score += 1
    
    # +1 if no major events
    if events.is_clean:
        score += 1
    else:
        warnings.append(events.warning)
    
    # +1 if liquid
    if liquidity.is_liquid:
        score += 1
    else:
        warnings.append(f"Wide spreads ({liquidity.avg_spread_pct:.1f}%)")
    
    # +1 if skew normal (no unusual directional pressure)
    if not skew.is_put_heavy and not skew.is_call_heavy:
        score += 1
    else:
        warnings.append(skew.interpretation)
    
    # Grade and recommendation
    if score >= 6:
        grade = "A"
        recommendation = "Strong"
    elif score >= 5:
        grade = "B"
        recommendation = "Moderate"
    elif score >= 4:
        grade = "C"
        recommendation = "Weak"
    else:
        grade = "D"
        recommendation = "Avoid"
    
    return ValidationResult(
        ticker=ticker_data.ticker,
        earnings=earnings,
        iv_rank=iv_rank,
        vol_premium=vol_premium,
        term_structure=term_structure,
        events=events,
        liquidity=liquidity,
        skew=skew,
        score=score,
        max_score=7,
        grade=grade,
        recommendation=recommendation,
        warnings=warnings
    )


def format_validation_result(v: ValidationResult) -> str:
    """Format validation result for display"""
    
    lines = [
        f"\n{'='*60}",
        f"VALIDATION: {v.ticker}",
        f"{'='*60}",
        f"",
        f"SCORE: {v.score}/{v.max_score} (Grade: {v.grade}) -> {v.recommendation}",
        f"",
        f"[1] Earnings {'[+]' if v.earnings.is_valid else '[X]'}",
        f"    {v.earnings.warning}",
        f"",
        f"[2] IV Rank {'[+]' if v.iv_rank.is_elevated else '[X]'}",
        f"    Rank: {v.iv_rank.iv_rank:.1f}% | {v.iv_rank.interpretation}",
        f"",
        f"[3] Vol Premium {'[+]' if v.vol_premium.is_rich else '[X]'}",
        f"    IV/HV(20d): {v.vol_premium.iv_hv_ratio_20d:.2f}x | {v.vol_premium.interpretation}",
        f"",
        f"[4] Term Structure {'[+]' if v.term_structure.is_backwardation else '[O]'}",
        f"    Shape: {v.term_structure.shape}",
        f"",
        f"[5] Events {'[+]' if v.events.is_clean else '[X]'}",
        f"    {v.events.warning}",
        f"",
        f"[6] Liquidity {'[+]' if v.liquidity.is_liquid else '[X]'}",
        f"    Avg Spread: {v.liquidity.avg_spread_pct:.1f}% (Grade: {v.liquidity.grade})",
        f"",
        f"[7] Skew {'[+]' if not (v.skew.is_put_heavy or v.skew.is_call_heavy) else '[X]'}",
        f"    {v.skew.interpretation}",
    ]

    if v.warnings:
        lines.append(f"\n[!] WARNINGS:")
        for w in v.warnings:
            w_clean = w.replace('[!]', '').replace('[+]', '').strip()
            lines.append(f"    - {w_clean}")
    
    return "\n".join(lines)
