# Preparation Checklist for Auri Trading Bot

This checklist outlines everything you need to prepare to run the Auri trading bot effectively.

---

### 1. **System & Environment Setup**
- [ ] **Python Installation**: Ensure you have Python 3.8 or newer installed on your system.
- [ ] **Git Installation**: Verify Git is installed for version control.
- [ ] **Virtual Environment**: Plan to use a Python virtual environment (`venv`) to manage dependencies cleanly.
- [ ] **Docker (for production deployment)**: If deploying with Docker, ensure Docker Desktop (or equivalent) is installed and running.

### 2. **Data Acquisition**
- [ ] **Historical Data for Backtesting**:
  - Acquire a CSV file with minute-level OHLC (Open, High, Low, Close) data for XAU/MYR (or XAU/USD and USD/MYR for indirect mode).
  - Ensure the data includes a `timestamp` column and is properly formatted.
  - The `src/backtest.py` script includes a dummy data generator for initial testing.

- [ ] **Live Data Feed Provider**:
  - **If `data.source_type` is 'direct'**: Identify and sign up for a reliable data provider that offers a real-time stream or frequent snapshots of XAU/MYR per gram.
  - **If `data.source_type` is 'indirect'**: Identify and sign up for:
    - A data provider for real-time XAU/USD prices.
    - An FX rate provider (like XE.com) for USD/MYR conversion.

### 3. **Brokerage Account Setup**
- [ ] **Chosen Broker**: Have an active trading account with your selected broker.
- [ ] **API Access Enabled**: Ensure API access is enabled for your account in your broker's settings.
- [ ] **API Key/Secret**: Generate your API credentials from your broker's platform.
- [ ] **Sufficient Funds**: Fund your live trading account with adequate capital, keeping your risk parameters in mind.

### 4. **Configuration (`config.yaml`) Review & Customization**
- [ ] **Review All Sections**: Go through every section of `config.yaml`.
- [ ] **Strategy Parameters**: Adjust `buy_zone_low`, `buy_zone_high`, `stop_loss_type`, `take_profit` levels, etc.
- [ ] **Risk Parameters**: Critically review `per_trade_risk_pct`, `daily_risk_cap_pct`, and `daily_circuit_breaker_pct` to match your risk tolerance.
- [ ] **Data Source Type**: Set `data.source_type` to either `direct` or `indirect`.
- [ ] **Broker Type**: Set `broker.type` to `paper` for testing or `rest` for live trading.
- [ ] **Time Filters**: Configure `quiet_hours`.
- [ ] **Alerts**: Set up `system.alerts.provider` (`telegram`, `email`, or `none`).

### 5. **Event Calendar (`events.json`)**
- [ ] **Populate Economic Events**: Consider adding significant economic event dates (e.g., central bank meetings, CPI releases) to `events.json`. This allows the bot to pause trading during volatile periods.
  - **Format**: A JSON array of UTC timestamps (e.g., `["2025-12-25T14:30:00Z"]`).

### 6. **Risk Management Plan (Beyond Code)**
- [ ] **Understand the Strategy**: Have a clear understanding of the trading logic and its assumptions.
- [ ] **Manual Override/Kill Switch Plan**: Know how to manually trigger the `kill_switch` in `config.yaml` in an emergency.
- [ ] **Monitoring Strategy**: Plan how you will monitor the bot's performance, logs, and alerts.
- [ ] **Emergency Shutdown Procedure**: Familiarize yourself with how to stop the bot quickly (e.g., `docker-compose down`).

---
By completing this checklist, you'll be well-prepared for a smooth and controlled operation of your Auri trading bot.
