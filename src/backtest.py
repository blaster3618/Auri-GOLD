# src/backtest.py
import asyncio
import random
from pathlib import Path

import numpy as np
import pandas as pd
from loguru import logger

from src.broker import PaperBroker, Order
from src.data import BarData
from src.portfolio import PortfolioManager
from src.risk import RiskManager
from src.strategy import TradingStrategy, TradeState
from src.utils import get_config, setup_logging


class Backtester:
    def __init__(self, config_path="config.yaml"):
        self.config = get_config(config_path)
        setup_logging(self.config.system)
        
        self.broker = PaperBroker(self.config)
        self.portfolio_manager = PortfolioManager(self.config, self.broker)
        self.risk_manager = RiskManager(self.config, self.broker)
        self.strategy = TradingStrategy(self.config)
        
        self.trade_log = []
        self.equity_curve = []
        
        logger.info("Backtester initialized.")

    def _load_data(self) -> pd.DataFrame:
        """Loads historical data for backtesting."""
        path = self.config.backtest.data_path
        logger.info(f"Loading historical data from {path}...")
        df = pd.read_csv(
            path,
            parse_dates=['timestamp'],
            index_col='timestamp'
        )
        # Ensure required columns are present
        required_cols = {'open', 'high', 'low', 'close'}
        if not required_cols.issubset(df.columns):
            raise ValueError(f"Historical data must contain {required_cols}")
        logger.info(f"Loaded {len(df)} bars of data.")
        return df

    async def run(self):
        """Runs the backtest simulation."""
        data = self._load_data()
        
        initial_equity = self.config.portfolio.initial_equity
        self.equity_curve.append({'timestamp': data.index[0], 'equity': initial_equity})

        for timestamp, row in data.iterrows():
            current_bar = BarData(
                timestamp=timestamp,
                open=row.open,
                high=row.high,
                low=row.low,
                close=row.close,
                volume=row.get('volume')
            )
            
            # 1. Update broker with current market price for P&L calculations
            self.broker.update_market_price(self.config.data.primary_symbol, current_bar.close)

            # 2. Check risk conditions
            if not await self.risk_manager.is_trade_allowed():
                continue

            # 3. Process the bar with the strategy to get desired orders
            desired_orders = self.strategy.add_bar(current_bar)

            # 4. Execute orders
            for order in desired_orders:
                await self._execute_order(order, current_bar)

            # 5. Record equity
            account_summary = await self.broker.get_account_summary()
            self.equity_curve.append({'timestamp': timestamp, 'equity': account_summary.equity})

        self._generate_report(data)

    async def _execute_order(self, order: Order, current_bar: BarData):
        """Simulates order execution, including slippage and fees."""
        # Simple slippage and spread simulation
        slippage = self.config.backtest.slippage_pct
        spread = self.config.backtest.spread_myr

        fill_price = 0
        if order.side == 'buy':
            # We buy at the 'ask' price, which is higher than the mid-price
            execution_price = current_bar.open * (1 + slippage) + spread / 2
            if order.type == 'limit' and execution_price > order.price:
                # Limit order won't fill if market moved away
                return 
            fill_price = min(execution_price, current_bar.high) # Can't fill higher than the bar's high
        else: # sell
            # We sell at the 'bid' price, which is lower
            execution_price = current_bar.open * (1 - slippage) - spread / 2
            if order.type == 'limit' and execution_price < order.price:
                return
            fill_price = max(execution_price, current_bar.low) # Can't fill lower than the bar's low
            
        order.price = fill_price
        
        # Calculate position size based on risk
        if order.side == 'buy' and self.strategy.active_trade:
             account = await self.broker.get_account_summary()
             stop_loss_price = self.strategy.active_trade.stop_loss_price
             total_quantity = self.portfolio_manager.calculate_position_size(
                 account.equity, order.price, stop_loss_price
             )
             order.quantity = round(total_quantity / max(self.config.strategy.max_tranches, 1), 4)
        
        if order.quantity == 0:
            logger.warning("Order execution skipped due to zero quantity.")
            return

        filled_order = await self.broker.place_order(order)
        if filled_order.status != 'filled' or filled_order.filled_price is None:
            logger.warning(f"Order {filled_order.id} was not filled. Status: {filled_order.status}")
            return

        self.strategy.on_order_fill(filled_order)
        
        self.trade_log.append({
            'timestamp': current_bar.timestamp,
            'order_id': filled_order.id,
            'symbol': filled_order.symbol,
            'side': filled_order.side,
            'type': filled_order.type,
            'quantity': filled_order.quantity,
            'price': filled_order.filled_price,
            'fee': filled_order.fee,
            'pnl': self.broker.account.positions.get(order.symbol, None).realized_pnl if filled_order.side == 'sell' else 0
        })

    def _generate_report(self, data: pd.DataFrame):
        """Calculates and saves performance metrics."""
        output_path = Path(self.config.backtest.output_path)
        output_path.mkdir(exist_ok=True)
        
        trade_df = pd.DataFrame(self.trade_log)
        equity_df = pd.DataFrame(self.equity_curve).set_index('timestamp')

        if trade_df.empty:
            logger.warning("No trades were executed during the backtest.")
            return

        # --- Calculate Metrics ---
        total_trades = len(trade_df[trade_df['side'] == 'buy'])
        winning_trades = len(trade_df[trade_df['pnl'] > 0])
        win_rate = (winning_trades / total_trades) if total_trades > 0 else 0
        
        total_pnl = trade_df['pnl'].sum()
        total_fees = trade_df['fee'].sum()
        net_pnl = total_pnl - total_fees
        
        gross_profit = trade_df[trade_df['pnl'] > 0]['pnl'].sum()
        gross_loss = abs(trade_df[trade_df['pnl'] < 0]['pnl'].sum())
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else float('inf')

        # Max Drawdown
        equity_df['cummax'] = equity_df['equity'].cummax()
        equity_df['drawdown'] = equity_df['cummax'] - equity_df['equity']
        equity_df['drawdown_pct'] = equity_df['drawdown'] / equity_df['cummax']
        max_drawdown = equity_df['drawdown_pct'].max()
        
        # Sharpe Ratio (simple version)
        daily_returns = equity_df['equity'].resample('D').last().pct_change().dropna()
        sharpe_ratio = (daily_returns.mean() / daily_returns.std()) * np.sqrt(252) if daily_returns.std() > 0 else 0


        # --- Save Reports ---
        report = f"""
        # Backtest Report
        
        - **Period:** {data.index[0]} to {data.index[-1]}
        - **Initial Equity:** {self.config.portfolio.initial_equity:,.2f} MYR
        - **Final Equity:** {equity_df['equity'].iloc[-1]:,.2f} MYR
        - **Net P&L:** {net_pnl:,.2f} MYR
        
        ## Performance Metrics
        - **Total Trades:** {total_trades}
        - **Win Rate:** {win_rate:.2%}
        - **Profit Factor:** {profit_factor:.2f}
        - **Max Drawdown:** {max_drawdown:.2%}
        - **Sharpe Ratio (annualized):** {sharpe_ratio:.2f}
        
        ## Costs
        - **Total Fees:** {total_fees:,.2f} MYR
        """
        
        print(report)
        
        with open(output_path / "report.md", "w") as f:
            f.write(report)
            
        trade_df.to_csv(output_path / "trade_log.csv", index=False)
        equity_df.to_csv(output_path / "equity_curve.csv")
        logger.success(f"Backtest report saved to {output_path.resolve()}")


if __name__ == '__main__':
    # Create dummy data for testing
    def create_dummy_data(path="data/historical_data.csv"):
        p = Path(path)
        p.parent.mkdir(exist_ok=True, parents=True)
        if p.exists():
            return
        
        print("Creating dummy historical data...")
        dates = pd.to_datetime(pd.date_range(start="2023-01-01", periods=5000, freq="min"))
        price = 570.0
        data = []
        for d in dates:
            o = price + random.uniform(-0.5, 0.5)
            h = o + random.uniform(0, 1)
            l = o - random.uniform(0, 1)
            c = l + random.uniform(0, (h-l))
            data.append({'timestamp': d, 'open': o, 'high': h, 'low': l, 'close': c})
            price = c
        pd.DataFrame(data).to_csv(path, index=False)

    create_dummy_data()
    
    backtester = Backtester()
    asyncio.run(backtester.run())
