"""
Forward Factor Calculator
Computes forward volatility using variance-additivity formula
"""

import numpy as np
from dataclasses import dataclass
from typing import Optional, Tuple


@dataclass
class ForwardFactorResult:
    """Container for Forward Factor calculation results"""
    ticker: str
    spot_price: float
    
    # Front tenor
    front_dte: int
    front_iv: float
    front_expiration: str
    
    # Back tenor
    back_dte: int
    back_iv: float
    back_expiration: str
    
    # Calculated values
    forward_iv: float
    forward_factor: float  # As decimal (0.20 = 20%)
    forward_factor_pct: float  # As percentage (20.0)
    
    # Term structure
    is_backwardation: bool  # front_iv > back_iv
    term_structure_slope: float  # (back_iv - front_iv) / (back_dte - front_dte)
    
    # Signal
    signal_triggered: bool
    signal_threshold: float


def calculate_forward_iv(front_iv: float, front_dte: int, 
                         back_iv: float, back_dte: int) -> Optional[float]:
    """
    Calculate forward implied volatility using variance-additivity formula
    
    σ(T1→T2) = sqrt((T2 * σ2² - T1 * σ1²) / (T2 - T1))
    
    Args:
        front_iv: Front tenor IV (as decimal, e.g., 0.30 for 30%)
        front_dte: Front tenor days to expiration
        back_iv: Back tenor IV (as decimal)
        back_dte: Back tenor days to expiration
        
    Returns:
        Forward IV or None if calculation fails
    """
    if front_dte >= back_dte:
        return None
    
    if front_iv <= 0 or back_iv <= 0:
        return None
    
    # Convert DTE to time fractions
    t1 = front_dte / 365.0
    t2 = back_dte / 365.0
    
    # Calculate variances
    var1 = front_iv ** 2
    var2 = back_iv ** 2
    
    # Forward variance
    forward_var = (t2 * var2 - t1 * var1) / (t2 - t1)
    
    # Check for negative variance (shouldn't happen in efficient markets)
    if forward_var < 0:
        return None
    
    # Forward volatility
    forward_iv = np.sqrt(forward_var)
    
    return forward_iv


def calculate_forward_factor(front_iv: float, forward_iv: float) -> Tuple[float, float]:
    """
    Calculate Forward Factor
    
    FF = (front_iv - forward_iv) / forward_iv
    
    Positive FF means front vol is expensive relative to forward vol
    
    Args:
        front_iv: Front tenor IV
        forward_iv: Calculated forward IV
        
    Returns:
        Tuple of (FF as decimal, FF as percentage)
    """
    if forward_iv <= 0:
        return (np.nan, np.nan)
    
    ff = (front_iv - forward_iv) / forward_iv
    ff_pct = ff * 100
    
    return (ff, ff_pct)


def compute_forward_factor(ticker: str, spot_price: float,
                           front_iv: float, front_dte: int, front_exp: str,
                           back_iv: float, back_dte: int, back_exp: str,
                           signal_threshold: float = 0.20) -> Optional[ForwardFactorResult]:
    """
    Complete Forward Factor calculation
    
    Args:
        ticker: Stock symbol
        spot_price: Current stock price
        front_iv: Front tenor ATM IV (as decimal)
        front_dte: Front tenor DTE
        front_exp: Front expiration date string
        back_iv: Back tenor ATM IV (as decimal)
        back_dte: Back tenor DTE
        back_exp: Back expiration date string
        signal_threshold: FF threshold for signal (default 20%)
        
    Returns:
        ForwardFactorResult or None
    """
    # Calculate forward IV
    forward_iv = calculate_forward_iv(front_iv, front_dte, back_iv, back_dte)
    
    if forward_iv is None:
        return None
    
    # Calculate Forward Factor
    ff, ff_pct = calculate_forward_factor(front_iv, forward_iv)
    
    if np.isnan(ff):
        return None
    
    # Term structure analysis
    is_backwardation = front_iv > back_iv
    term_slope = (back_iv - front_iv) / (back_dte - front_dte) * 100  # Per day, in vol points
    
    # Signal check
    signal_triggered = ff >= signal_threshold
    
    return ForwardFactorResult(
        ticker=ticker,
        spot_price=spot_price,
        front_dte=front_dte,
        front_iv=front_iv,
        front_expiration=front_exp,
        back_dte=back_dte,
        back_iv=back_iv,
        back_expiration=back_exp,
        forward_iv=forward_iv,
        forward_factor=ff,
        forward_factor_pct=ff_pct,
        is_backwardation=is_backwardation,
        term_structure_slope=term_slope,
        signal_triggered=signal_triggered,
        signal_threshold=signal_threshold
    )


def format_ff_result(result: ForwardFactorResult) -> str:
    """Format result for display"""
    status = "✓ SIGNAL" if result.signal_triggered else "✗ No Signal"
    structure = "BACKWARDATION" if result.is_backwardation else "Contango"
    
    return f"""
{result.ticker} @ ${result.spot_price:.2f}
├── Front: {result.front_iv*100:.1f}% IV ({result.front_dte} DTE) - {result.front_expiration}
├── Back:  {result.back_iv*100:.1f}% IV ({result.back_dte} DTE) - {result.back_expiration}
├── Forward IV: {result.forward_iv*100:.1f}%
├── Forward Factor: {result.forward_factor_pct:+.1f}% (threshold: {result.signal_threshold*100:.0f}%)
├── Term Structure: {structure}
└── Status: {status}
"""
