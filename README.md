# Gold Price Tracking Telegram Bot

A Telegram bot that tracks gold prices at Bao Tin Manh Hai (Bảo Tín Mạnh Hải), PNJ and DOJI and posts an update to a Telegram channel when any of them changes.

## Features

- **Bao Tin Manh Hai**: Kim Gia Bảo 24K, from the site's own price API (`baotinmanhhai.vn/api/graphql`), with the homepage price cards as a fallback
- **PNJ**: "PNJ" gold at the Hà Nội location, from the API behind [giavang.pnj.com.vn](https://giavang.pnj.com.vn/) (`edge-cf-api.pnj.io/ecom-frontend/v3/get-gold-price`)
- **DOJI**: NHẪN TRÒN 9999 HƯNG THỊNH VƯỢNG, from the API behind [banggia.doji.vn/gold-price](https://banggia.doji.vn/gold-price) (`/api/TablePrice/GetTablePrice`; the response is AES-encrypted with a key taken from the site's JS bundle, so it may need updating if DOJI rotates it)
- All prices are normalized to VND/chỉ
- Posts one combined message to a Telegram channel whenever any source's price changes (changed sources are marked 🔄; a source that fails to load is shown as unavailable)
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

- `main.py`: Main bot code (price scrapers + Telegram job)
- `Dockerfile`: Docker configuration
- `docker-compose.yml`: Docker Compose configuration
- `.env`: Environment variables (do not commit to source control)
- `pyproject.toml` / `uv.lock`: Project dependencies and metadata
