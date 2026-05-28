# Auri GOLD

Automated paper-trading and backtesting toolkit for XAU/MYR gold strategies. The project is structured around replaceable data, broker, strategy, portfolio, and risk modules so it can run safely in simulation before any real broker integration is attempted.

> This repository is for research and engineering practice. It is not financial advice and should not be connected to live funds without independent review, broker-specific testing, and risk controls.

## Features

- Simulated direct and indirect XAU/MYR market data providers
- Paper broker with complete simulated fills, position tracking, fees, and daily P&L
- Low-price ladder entry strategy with stop-loss, staged take-profit, and trailing-stop logic
- Portfolio sizing based on account equity and per-trade risk
- Daily risk cap, circuit breaker, and kill switch controls
- CSV backtesting with report, trade log, and equity curve outputs
- Docker and Docker Compose support for repeatable dry-run execution

## Project Layout

```text
Auri GOLD/
|-- src/
|   |-- backtest.py          # Historical simulation runner
|   |-- broker.py            # Paper broker and broker interface
|   |-- data.py              # Market data providers and resampler
|   |-- main_live.py         # Live/paper trading loop
|   |-- portfolio.py         # Position sizing and portfolio checks
|   |-- risk.py              # Daily risk controls
|   |-- strategy.py          # Ladder-entry strategy
|   `-- utils.py             # Config, logging, and alerting
|-- tests/                   # Smoke tests for core components
|-- docs/                    # Setup guide and readiness checklist
|-- data/                    # Local historical CSVs; ignored except samples
|-- logs/                    # Runtime logs; ignored except placeholder
|-- backtest_results/        # Generated reports; ignored except placeholder
|-- config.yaml              # Default local configuration
|-- test_config.yaml         # Test configuration
|-- .env.example             # Secret/template environment variables
|-- Dockerfile
`-- docker-compose.yml
```

## Quick Start

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m unittest discover
```

Copy `.env.example` to `.env` only when you need API keys or alerting credentials. The default configuration uses simulated data and a paper broker.

## Run Paper Trading

```bash
python -m src.main_live --dry-run
```

The bot writes runtime logs to `logs/trading_bot.log` and trade-journal events to `trading_journal.jsonl`.

## Run A Backtest

Place a historical OHLC CSV at the path configured in `config.yaml`:

```yaml
backtest:
  data_path: "data/historical_data.csv"
```

Required columns are:

```text
timestamp,open,high,low,close
```

Then run:

```bash
python -m src.backtest
```

Generated output is written to `backtest_results/`.

## Docker

```bash
docker compose up --build
```

The compose command runs the bot in dry-run mode by default.

## Safety Checklist

Before publishing or extending this project:

- Keep `.env`, logs, journals, raw historical data, and generated reports out of GitHub.
- Use paper mode until broker-specific order placement and reconciliation are fully tested.
- Review `docs/PREPARATION_CHECKLIST.md` before considering live trading.
- Add broker-specific integration tests before enabling `broker.type: rest`.
