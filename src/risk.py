# src/risk.py
from datetime import datetime, time
from loguru import logger
from typing import Optional

from src.broker import Broker, Account, Position
from src.utils import AppConfig, get_alert_provider, get_config


class RiskManager:
    """
    Manages trading risk, including daily drawdown limits and kill switch.
    """

    def __init__(self, config: AppConfig, broker: Broker):
        self.config = config
        self.risk_config = config.risk
        self.filters_config = config.filters
        self.broker = broker
        
        self.start_of_day_equity: Optional[float] = None
        self.last_check_date: Optional[datetime.date] = None
        self.is_circuit_breaker_tripped: bool = False
        self.alert_provider = get_alert_provider(config.system.alerts)
        
        logger.info("RiskManager initialized.")

    async def initialize_day(self):
        """Sets the starting equity for the day."""
        today = datetime.utcnow().date()
        if self.last_check_date != today or self.start_of_day_equity is None:
            account_summary = await self.broker.get_account_summary()
            if account_summary:
                self.start_of_day_equity = account_summary.equity
                self.last_check_date = today
                self.is_circuit_breaker_tripped = False
                # Reset the broker's daily P&L counter
                if hasattr(self.broker, 'account'):
                    self.broker.account.daily_realized_pnl = 0.0
                logger.info(f"Initialized RiskManager for {today}. Starting equity: {self.start_of_day_equity:.2f} MYR.")

    def is_kill_switch_active(self) -> bool:
        """Checks if the global kill switch is active."""
        if self.filters_config.kill_switch:
            logger.critical("KILL SWITCH is active. All new trading is disabled.")
            return True
        return False

    async def is_trade_allowed(self) -> bool:
        """
        Primary risk check before placing a new trade.
        Verifies the kill switch and daily circuit breaker status.
        """
        if self.is_kill_switch_active():
            return False

        await self.initialize_day() # Ensure day is initialized

        if self.is_circuit_breaker_tripped:
            logger.warning("Circuit breaker is tripped. No new trades allowed for today.")
            return False

        # Check daily drawdown
        account_summary = await self.broker.get_account_summary()
        if not account_summary:
            logger.error("Cannot perform risk checks without account summary.")
            return False

        daily_pnl = account_summary.daily_realized_pnl
        drawdown_pct = 0
        if self.start_of_day_equity > 0:
            drawdown_pct = abs(daily_pnl / self.start_of_day_equity) if daily_pnl < 0 else 0

        # Check against daily risk cap
        daily_cap = self.risk_config.daily_risk_cap_pct
        if drawdown_pct >= daily_cap:
             logger.warning(f"Daily risk cap reached. Drawdown: {drawdown_pct:.2%}, Cap: {daily_cap:.2%}. No new trades.")
             # This is a soft stop for new trades, not a circuit breaker.
             return False

        # Check against circuit breaker
        circuit_breaker_limit = self.risk_config.daily_circuit_breaker_pct
        if drawdown_pct >= circuit_breaker_limit:
            self.is_circuit_breaker_tripped = True
            message = (
                f"CIRCUIT BREAKER TRIPPED! Daily drawdown of {drawdown_pct:.2%} "
                f"exceeds the limit of {circuit_breaker_limit:.2%}. "
                f"No new trades will be opened for the rest of the day."
            )
            logger.critical(message)
            self.alert_provider.send(message, "CRITICAL: CIRCUIT BREAKER")
            return False
            
        return True


if __name__ == '__main__':
    import asyncio
    from src.broker import PaperBroker, Order
    
    async def main():
        config = get_config()
        broker = PaperBroker(config)
        risk_manager = RiskManager(config, broker)

        await risk_manager.initialize_day()
        print(f"Start of day equity: {risk_manager.start_of_day_equity}")

        # --- Check if trade is allowed ---
        print(f"\nIs trade allowed initially? {await risk_manager.is_trade_allowed()}")
        
        # --- Simulate a losing trade that trips the circuit breaker ---
        print("\n--- Simulating a large loss ---")
        
        # We need to manually adjust equity for this test
        loss_amount = config.portfolio.initial_equity * config.risk.daily_circuit_breaker_pct
        
        # Simulate a trade that realizes this loss
        initial_pos = Position(symbol="XAU/MYR", quantity=100, average_entry_price=570)
        broker.account.positions["XAU/MYR"] = initial_pos
        
        # This sell order will realize the PNL
        sell_price = initial_pos.average_entry_price - (loss_amount / initial_pos.quantity)
        
        sell_order = Order(symbol="XAU/MYR", side="sell", type="market", price=sell_price, quantity=100)
        await broker.place_order(sell_order)

        summary = await broker.get_account_summary()
        print(f"Daily Realized PNL: {summary.daily_realized_pnl:.2f}")
        print(f"Current Equity: {summary.equity:.2f}")

        # Check again
        print(f"Is trade allowed after loss? {await risk_manager.is_trade_allowed()}")
        print(f"Is circuit breaker tripped? {risk_manager.is_circuit_breaker_tripped}")

        # --- Test Kill Switch ---
        print("\n--- Testing Kill Switch ---")
        risk_manager.filters_config.kill_switch = True
        print(f"Is trade allowed with kill switch on? {await risk_manager.is_trade_allowed()}")

    asyncio.run(main())
