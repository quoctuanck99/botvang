# Gold Price Tracking Telegram Bot

A Telegram bot that tracks the gold price at Bao Tin Manh Hai (Bảo Tín Mạnh Hải) and posts an update to a Telegram channel when the price changes.

## Features

- Fetches the Kim Gia Bảo 24K buy/sell price from Bao Tin Manh Hai's own price API (`baotinmanhhai.vn/api/graphql`), with the homepage price cards as a fallback
- Posts a message to a Telegram channel whenever the price changes
- Configurable check interval
- Docker support for easy deployment

## Setup and Deployment

Requires Python 3 (the Docker image uses 3.11) and [uv](https://docs.astral.sh/uv/). The bot uses the `python-telegram-bot` 13.x API (pinned to `<14`).

### Local Development

1. Install dependencies:
   ```
   uv sync
   ```

2. Create a `.env` file (see [Environment Variables](#environment-variables)):
   ```
   TELEGRAM_BOT_TOKEN=your_bot_token
   TELEGRAM_CHANNEL_ID=@your_channel_id
   INTERVAL=3600
   ```

3. Run the bot:
   ```
   uv run python main.py
   ```

### Docker Deployment

1. Make sure your `.env` file is set up with the correct credentials

2. Build and run using Docker Compose:
   ```
   docker-compose up -d --build
   ```

3. Check logs:
   ```
   docker-compose logs -f
   ```

## Environment Variables

| Name | Required | Description |
| --- | --- | --- |
| `TELEGRAM_BOT_TOKEN` | yes | Your Telegram bot token from BotFather |
| `TELEGRAM_CHANNEL_ID` | yes | Your Telegram channel ID (e.g. `@YourChannelName`); the bot must be an admin of the channel |
| `INTERVAL` | no | Seconds between price checks (default `3600`) |

## Project Structure

- `main.py`: Main bot code (price scraper + Telegram job)
- `Dockerfile`: Docker configuration
- `docker-compose.yml`: Docker Compose configuration
- `.env`: Environment variables (do not commit to source control)
- `pyproject.toml` / `uv.lock`: Project dependencies and metadata
