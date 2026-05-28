# How to Run the Auri Trading Bot From Scratch

This guide provides step-by-step instructions to set up and run your trading bot on a new machine.

## 1. Prerequisites

- **Python**: Make sure you have Python 3.8 or newer installed. You can download it from [python.org](https://www.python.org/downloads/).
- **Git**: Required for version control (optional for initial setup if you just copy the files).

## 2. Project Setup

1.  **Create the Project Folder:**
    Create a new folder for your bot. Let's call it `Auri`.

2.  **Place Files:**
    Copy all the files and folders (`src`, `tests`, `config.yaml`, etc.) into the `Auri` directory.

3.  **Navigate into the Directory:**
    Open your terminal or command prompt and navigate into the project folder:
    ```bash
    cd path/to/Auri
    ```

## 3. Installation and Configuration

1.  **Create a Virtual Environment (Recommended):**
    This keeps your project dependencies isolated.
    ```bash
    python -m venv venv
    ```
    Activate it:
    -   **Windows:** `venv\Scripts\activate`
    -   **macOS/Linux:** `source venv/bin/activate`

2.  **Install Dependencies:**
    Install all the required Python libraries.
    ```bash
    pip install -r requirements.txt
    ```

3.  **Configure Secrets:**
    The bot needs API keys and other secrets to run. Copy the example `.env` file:
    ```bash
    # For Windows
    copy .env.example .env

    # For macOS/Linux
    cp .env.example .env
    ```
    Now, open the `.env` file with a text editor and replace the placeholder values with your actual credentials.

4.  **Review `config.yaml`:**
    Open `config.yaml` to review all the non-secret parameters, such as strategy rules, risk limits, and file paths. The defaults are sensible, but you can customize them to your needs.

## 4. Running the Bot

### Backtesting

Before going live, always run a backtest on historical data.

1.  **Get Data:** Make sure you have a historical data CSV file as specified in the `README.md`. For a first run, the included dummy data generator will create a file at `data/historical_data.csv`.

2.  **Run the Backtest Script:**
    ```bash
    python src/backtest.py
    ```
    The results will be printed to the console and saved in the `backtest_results` directory.

### Live/Paper Trading

1.  **Select Broker Type:**
    In `config.yaml`, ensure `broker.type` is set to `paper` (for simulated trading) or `rest` (for live trading).

2.  **Run the Live Bot:**
    -   To run in **paper trading mode** (safest option, highly recommended):
        ```bash
        python src/main_live.py --dry-run
        ```
    -   To run in **live mode** (connects to your real broker account, **use with caution!**):
        ```bash
        python src/main_live.py
        ```

## 5. Running with Docker (Recommended for Production)

Using Docker simplifies deployment and ensures a consistent environment.

1.  **Install Docker:**
    Download and install Docker Desktop from the [official Docker website](https://www.docker.com/products/docker-desktop).

2.  **Build and Run the Container:**
    Make sure your `.env` file is configured correctly. Then, run the following command in your terminal:
    ```bash
    docker-compose up --build -d
    ```
    -   `--build` rebuilds the image if you've made code changes.
    -   `-d` runs the container in the background (detached mode).

3.  **Manage the Container:**
    -   **View logs:** `docker-compose logs -f`
    -   **Stop the bot:** `docker-compose down`
    -   **Restart the bot:** `docker-compose restart`
