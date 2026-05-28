# src/portfolio.py
from loguru import logger
from typing import Optional

from src.broker import Broker, Account, Position
from src.utils import AppConfig, get_config

class PortfolioManager:
    """
    Manages position sizing, overall portfolio P&L, and equity.
    """

    def __init__(self, config: AppConfig, broker: Broker):
        self.config = config
        self.broker = broker
        self.risk_config = config.risk
        self.portfolio_config = config.portfolio
        logger.info("PortfolioManager initialized.")

    async def get_account_state(self) -> Optional[Account]:
        """Retrieves the current account state from the broker."""
        try:
            return await self.broker.get_account_summary()
        except Exception as e:
            logger.error(f"Could not retrieve account summary: {e}")
            return None

    def calculate_position_size(self, current_equity: float, entry_price: float, stop_loss_price: float) -> float:
        """
        Calculates the position size in units (grams of gold) based on risk parameters.
        
        Args:
            current_equity: The current total equity of the account.
            entry_price: The intended entry price for the trade.
            stop_loss_price: The price at which the trade will be exited for a loss.
            
        Returns:
            The number of units (grams) to trade.
        """
        risk_per_trade_pct = self.risk_config.per_trade_risk_pct
        
        # Calculate the risk amount in MYR
        risk_amount_myr = current_equity * risk_per_trade_pct
        
        # Calculate the risk per unit (gram)
        risk_per_unit = entry_price - stop_loss_price
        
        if risk_per_unit <= 0:
            logger.warning("Stop loss price must be below entry price for a long position.")
            return 0.0

        # Calculate the number of units to trade
        position_size = risk_amount_myr / risk_per_unit
        
        # Ensure the position size does not exceed the configured maximum
        max_size = self.portfolio_config.max_units_per_trade
        if position_size > max_size:
            logger.warning(f"Calculated position size ({position_size:.2f}) exceeds max "
                           f"({max_size}). Capping size to max.")
            position_size = max_size
            
        logger.info(f"Calculated position size: {position_size:.2f} units. "
                    f"Risking {risk_amount_myr:.2f} MYR on a {risk_per_unit:.2f} MYR/unit price difference.")
                    
        return round(position_size, 4) # Round to a reasonable precision for grams

    async def can_open_new_trade(self) -> bool:
        """Checks if a new trade can be opened based on max_open_trades."""
        try:
            open_positions = 0
            # A more robust check might involve querying the broker for all non-zero positions
            # For paper/simple brokers, checking our internal state is sufficient.
            summary = await self.broker.get_account_summary()
            if summary:
                for symbol, pos in summary.positions.items():
                    if pos.quantity > 0:
                        open_positions += 1
            
            if open_positions < self.portfolio_config.max_open_trades:
                return True
            
            logger.warning(f"Cannot open new trade. Already at max open trades ({self.portfolio_config.max_open_trades}).")
            return False
        except Exception as e:
            logger.error(f"Error checking open trade capacity: {e}")
            return False


if __name__ == '__main__':
    import asyncio
    from src.broker import PaperBroker

    async def main():
        config = get_config()
        broker = PaperBroker(config)
        portfolio_manager = PortfolioManager(config, broker)

        # Get initial account state
        account_state = await portfolio_manager.get_account_state()
        print(f"Initial Equity: {account_state.equity}")

        # --- Example 1: Calculate position size ---
        print("\n--- Calculating Position Size ---")
        entry = 570.0
        stop = 565.0
        
        size = portfolio_manager.calculate_position_size(
            current_equity=account_state.equity,
            entry_price=entry,
            stop_loss_price=stop
        )
        print(f"For an entry at {entry} and stop at {stop}, position size is: {size} grams")
        
        # --- Example 2: Check if new trade can be opened ---
        print(f"\nCan open trade? {await portfolio_manager.can_open_new_trade()}")

        # Simulate opening a position
        from src.broker import Order
        await broker.place_order(Order(symbol="XAU/MYR", side="buy", type="market", price=entry, quantity=size))
        print(f"Simulated opening a position of {size} grams.")
        
        # Check again (assuming we don't have a multi-position aware broker yet for this example)
        # This will be more meaningful in the main loop where we track positions
        # For now, this check is simple. Let's add dummy positions to test the limit.
        broker.account.positions['DUMMY/A'] = Position(symbol="DUMMY/A", quantity=10, average_entry_price=100)
        broker.account.positions['DUMMY/B'] = Position(symbol="DUMMY/B", quantity=10, average_entry_price=100)
        broker.account.positions['DUMMY/C'] = Position(symbol="DUMMY/C", quantity=10, average_entry_price=100)
        broker.account.positions['DUMMY/D'] = Position(symbol="DUMMY/D", quantity=10, average_entry_price=100)

        print(f"\nAfter simulating more positions...")
        print(f"Can open trade? {await portfolio_manager.can_open_new_trade()}")


    asyncio.run(main())
