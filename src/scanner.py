#!/usr/bin/env python3
"""
Forward Factor Scanner
Main entry point - scans for FF opportunities with full validation

Usage:
    python scanner.py --tickers AAPL,TSLA,NVDA
    python scanner.py --tickers AAPL --t1 30 --t2 60
    python scanner.py --file watchlist.txt --threshold 0.15
    python scanner.py --tickers SPY --interval 300  # Poll every 5 min
"""

import argparse
import json
import time
import sys
from datetime import datetime
from pathlib import Path
from typing import List, Optional
import pandas as pd
import yfinance as yf

# Local imports
from data_fetcher import (
    get_ticker_data,
    get_option_chain,
    find_nearest_expiration,
    TickerData,
    OptionChainData
)
from forward_factor import (
    compute_forward_factor,
    format_ff_result,
    ForwardFactorResult
)
from validators import (
    run_all_validations,
    format_validation_result,
    ValidationResult
)
from stock_lists import (
    get_stock_list,
    list_available_lists
)
from trade_recommendations import (
    generate_calendar_spread,
    generate_diagonal_spread,
    format_trade_recommendation
)


class ForwardFactorScanner:
    """Main scanner class"""
    
    def __init__(self, config: dict):
        self.config = config
        self.results: List[dict] = []
        
    def scan_ticker(self, ticker: str) -> Optional[dict]:
        """
        Scan a single ticker for FF opportunities
        
        Args:
            ticker: Stock symbol
            
        Returns:
            Dict with FF result and validation, or None
        """
        print(f"\n{'-'*50}")
        print(f"Scanning: {ticker}")
        print(f"{'-'*50}")
        
        # Fetch ticker data
        ticker_data = get_ticker_data(ticker)
        if not ticker_data:
            print(f"  [X] Failed to fetch data for {ticker}")
            return None
        
        print(f"  [+] Spot: ${ticker_data.spot_price:.2f}")
        print(f"  [+] Found {len(ticker_data.expirations)} expirations")
        
        # Get target DTEs from config
        t1 = self.config.get('t1_dte', 30)
        t2 = self.config.get('t2_dte', 60)
        t1_buffer = self.config.get('t1_buffer', 15)
        t2_buffer = self.config.get('t2_buffer', 20)
        
        # Find nearest expirations
        front_exp = find_nearest_expiration(ticker_data.expirations, t1, t1_buffer)
        back_exp = find_nearest_expiration(ticker_data.expirations, t2, t2_buffer)
        
        if not front_exp or not back_exp:
            print(f"  [X] Could not find suitable expirations for {t1}/{t2} DTE")
            return None
        
        if front_exp >= back_exp:
            print(f"  [X] Front expiration must be before back expiration")
            return None
        
        # Fetch option chains
        stock = yf.Ticker(ticker)
        
        front_exp_str = front_exp.strftime('%Y-%m-%d')
        back_exp_str = back_exp.strftime('%Y-%m-%d')
        
        front_chain = get_option_chain(stock, front_exp_str, ticker_data.spot_price)
        back_chain = get_option_chain(stock, back_exp_str, ticker_data.spot_price)
        
        if not front_chain or not back_chain:
            print(f"  [X] Failed to fetch option chains")
            return None
        
        print(f"  [+] Front: {front_exp_str} ({front_chain.dte} DTE) IV={front_chain.atm_iv*100:.1f}%")
        print(f"  [+] Back:  {back_exp_str} ({back_chain.dte} DTE) IV={back_chain.atm_iv*100:.1f}%")
        
        # Store chains in ticker_data
        ticker_data.option_chains[front_exp_str] = front_chain
        ticker_data.option_chains[back_exp_str] = back_chain
        
        # Calculate Forward Factor
        ff_result = compute_forward_factor(
            ticker=ticker,
            spot_price=ticker_data.spot_price,
            front_iv=front_chain.atm_iv,
            front_dte=front_chain.dte,
            front_exp=front_exp_str,
            back_iv=back_chain.atm_iv,
            back_dte=back_chain.dte,
            back_exp=back_exp_str,
            signal_threshold=self.config.get('ff_threshold', 0.20)
        )
        
        if not ff_result:
            print(f"  [X] Failed to calculate Forward Factor")
            return None
        
        print(f"\n{format_ff_result(ff_result)}")
        
        # Run validations
        validation = run_all_validations(
            ticker_data,
            front_chain,
            back_chain,
            front_chain.dte,
            back_chain.dte
        )
        
        print(format_validation_result(validation))

        # Generate trade recommendation if signal triggered
        if ff_result.signal_triggered and validation.score >= 4:
            # Generate ATM calendar spread (primary strategy)
            trade_rec = generate_calendar_spread(
                ticker=ticker,
                spot_price=ticker_data.spot_price,
                front_chain=front_chain,
                back_chain=back_chain,
                strike_selection="atm"
            )

            if trade_rec:
                print(format_trade_recommendation(trade_rec))

        # Compile result
        result = {
            'ticker': ticker,
            'timestamp': datetime.now().isoformat(),
            'spot_price': ticker_data.spot_price,
            'front_exp': front_exp_str,
            'front_dte': front_chain.dte,
            'front_iv': front_chain.atm_iv,
            'back_exp': back_exp_str,
            'back_dte': back_chain.dte,
            'back_iv': back_chain.atm_iv,
            'forward_iv': ff_result.forward_iv,
            'forward_factor': ff_result.forward_factor,
            'forward_factor_pct': ff_result.forward_factor_pct,
            'signal_triggered': ff_result.signal_triggered,
            'term_structure': ff_result.is_backwardation and "Backwardation" or "Contango",
            'validation_score': validation.score,
            'validation_grade': validation.grade,
            'recommendation': validation.recommendation,
            'iv_rank': validation.iv_rank.iv_rank,
            'iv_hv_ratio': validation.vol_premium.iv_hv_ratio_20d,
            'liquidity_grade': validation.liquidity.grade,
            'has_earnings': not validation.earnings.is_valid,
            'warnings': validation.warnings
        }
        
        self.results.append(result)
        return result
    
    def scan_all(self, tickers: List[str]) -> List[dict]:
        """Scan multiple tickers"""
        results = []
        
        for ticker in tickers:
            try:
                result = self.scan_ticker(ticker.strip().upper())
                if result:
                    results.append(result)
            except Exception as e:
                print(f"Error scanning {ticker}: {e}")
            
            # Small delay to be nice to yfinance
            time.sleep(0.5)
        
        return results
    
    def generate_report(self, results: List[dict]) -> pd.DataFrame:
        """Generate summary report"""
        if not results:
            return pd.DataFrame()
        
        df = pd.DataFrame(results)
        
        # Sort by FF (descending) then validation score
        df = df.sort_values(
            ['signal_triggered', 'forward_factor_pct', 'validation_score'],
            ascending=[False, False, False]
        )
        
        return df
    
    def save_results(self, results: List[dict], output_dir: str = 'output'):
        """Save results to CSV and JSON"""
        if not results:
            print("\nNo results to save.")
            return
        
        output_path = Path(output_dir)
        output_path.mkdir(exist_ok=True)
        
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        
        # CSV
        df = self.generate_report(results)
        csv_path = output_path / f'ff_scan_{timestamp}.csv'
        df.to_csv(csv_path, index=False)
        print(f"\n[+] Saved CSV: {csv_path}")

        # JSON (full detail)
        json_path = output_path / f'ff_scan_{timestamp}.json'
        with open(json_path, 'w') as f:
            json.dump(results, f, indent=2, default=str)
        print(f"[+] Saved JSON: {json_path}")
        
        return csv_path, json_path


def print_summary(results: List[dict]):
    """Print summary table"""
    if not results:
        print("\nNo results to display.")
        return

    print("\n" + "="*80)
    print("SUMMARY")
    print("="*80)

    # Filter to signals only
    signals = [r for r in results if r['signal_triggered']]

    if signals:
        print(f"\n>> SIGNALS FOUND: {len(signals)}")
        print("-"*80)

        for r in sorted(signals, key=lambda x: -x['forward_factor_pct']):
            status = "[**]" if r['validation_score'] >= 5 else "[!]"
            print(f"{status} {r['ticker']:6} | FF: {r['forward_factor_pct']:+5.1f}% | "
                  f"Score: {r['validation_score']}/7 ({r['validation_grade']}) | "
                  f"{r['recommendation']}")
            if r['warnings']:
                for w in r['warnings'][:2]:
                    # Remove emoji from warnings
                    w_clean = w.replace('⚠️', '!').replace('✓', '+')
                    print(f"         -> {w_clean}")
    else:
        print("\nNo signals found above threshold.")
    
    # Summary stats
    print("\n" + "-"*80)
    print(f"Tickers scanned: {len(results)}")
    print(f"Signals (FF > threshold): {len(signals)}")
    strong = len([r for r in results if r['validation_score'] >= 5 and r['signal_triggered']])
    print(f"Strong opportunities (Score >=5): {strong}")


def main():
    parser = argparse.ArgumentParser(
        description='Forward Factor Scanner - Find volatility term structure opportunities'
    )
    
    parser.add_argument(
        '--tickers', '-t',
        type=str,
        help='Comma-separated list of tickers (e.g., AAPL,TSLA,NVDA)'
    )
    
    parser.add_argument(
        '--file', '-f',
        type=str,
        help='File with tickers (one per line)'
    )

    parser.add_argument(
        '--list', '-l',
        type=str,
        help='Use predefined stock list (top100, tech, financial, healthcare, energy, meme, etfs)'
    )

    parser.add_argument(
        '--show-lists',
        action='store_true',
        help='Show available stock lists and exit'
    )

    parser.add_argument(
        '--t1',
        type=int,
        default=30,
        help='Front tenor target DTE (default: 30)'
    )
    
    parser.add_argument(
        '--t2',
        type=int,
        default=60,
        help='Back tenor target DTE (default: 60)'
    )
    
    parser.add_argument(
        '--threshold',
        type=float,
        default=0.20,
        help='FF signal threshold (default: 0.20 = 20%%)'
    )
    
    parser.add_argument(
        '--interval',
        type=int,
        default=0,
        help='Polling interval in seconds (0 = single run)'
    )
    
    parser.add_argument(
        '--config',
        type=str,
        help='Path to config JSON file'
    )
    
    parser.add_argument(
        '--output', '-o',
        type=str,
        default='output',
        help='Output directory (default: output)'
    )
    
    args = parser.parse_args()

    # Handle --show-lists
    if args.show_lists:
        list_available_lists()
        sys.exit(0)

    # Build config
    config = {
        't1_dte': args.t1,
        't2_dte': args.t2,
        't1_buffer': 15,
        't2_buffer': 20,
        'ff_threshold': args.threshold
    }
    
    # Load config file if provided
    if args.config:
        try:
            with open(args.config) as f:
                file_config = json.load(f)
                config.update(file_config)
        except Exception as e:
            print(f"Warning: Could not load config file: {e}")
    
    # Get tickers
    tickers = []

    if args.tickers:
        tickers = [t.strip() for t in args.tickers.split(',')]

    if args.file:
        try:
            with open(args.file) as f:
                tickers.extend([line.strip() for line in f if line.strip()])
        except Exception as e:
            print(f"Error reading ticker file: {e}")
            sys.exit(1)

    if args.list:
        try:
            list_tickers = get_stock_list(args.list)
            tickers.extend(list_tickers)
            print(f"Loaded {len(list_tickers)} tickers from '{args.list}' list\n")
        except ValueError as e:
            print(f"Error: {e}")
            sys.exit(1)

    if not tickers:
        print("Error: No tickers provided. Use --tickers, --file, or --list")
        parser.print_help()
        sys.exit(1)
    
    # Remove duplicates, preserve order
    tickers = list(dict.fromkeys(tickers))

    print("\n" + "="*62)
    print("           Forward Factor Scanner")
    print("="*62)
    print(f"  Tickers:   {len(tickers)}")
    print(f"  Timeframe: {args.t1}/{args.t2} DTE")
    print(f"  Threshold: {args.threshold*100:.0f}%")
    print("="*62 + "\n")
    
    scanner = ForwardFactorScanner(config)
    
    def run_scan():
        results = scanner.scan_all(tickers)
        print_summary(results)
        scanner.save_results(results, args.output)
        return results
    
    if args.interval > 0:
        # Polling mode
        print(f"🔄 Polling mode: scanning every {args.interval} seconds")
        print("   Press Ctrl+C to stop\n")
        
        try:
            while True:
                run_scan()
                print(f"\n⏳ Next scan in {args.interval} seconds...")
                time.sleep(args.interval)
        except KeyboardInterrupt:
            print("\n\n👋 Stopped by user")
    else:
        # Single run
        run_scan()


if __name__ == '__main__':
    main()
