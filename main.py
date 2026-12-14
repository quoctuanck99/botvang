import logging

import requests
from bs4 import BeautifulSoup
from telegram.ext import Updater
from datetime import datetime
import os
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("botvang")

# Get credentials from environment variables
TELEGRAM_BOT_TOKEN = os.environ.get('TELEGRAM_BOT_TOKEN')
# Telegram channel ID (e.g., @YourChannelName)
TELEGRAM_CHANNEL_ID = os.environ.get('TELEGRAM_CHANNEL_ID')

INTERVAL = int(os.environ.get("INTERVAL", 3600))

SOURCE_NAME = 'Bao Tin Manh Hai'
SOURCE_URL = "https://baotinmanhhai.vn"

# Last price sent, to detect changes
previous_price = None

REQUEST_TIMEOUT = 20  # seconds
HTTP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    ),
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
}

# The site loads its price board from its own GraphQL endpoint.
BTMH_GRAPHQL_URL = "https://baotinmanhhai.vn/api/graphql"
BTMH_GOLD_RATES_QUERY = "query { goldRates { items { code name buy_price sell_price unit } } }"
# Product to report (matched by code from the API, or by name from the HTML fallback).
BTMH_PRODUCT_CODE = "KGB"
BTMH_PRODUCT_NAME = "Kim Gia Bảo 24K"


def _to_int(value):
    """Parse a price like 13100000 or "13.100.000" into an int (None if empty)."""
    if isinstance(value, (int, float)):
        return int(value)
    digits = ''.join(filter(str.isdigit, str(value or '')))
    return int(digits) if digits else None


def _is_valid_price(price):
    # BTMH uses 0/1 as a placeholder for "not traded"
    return price is not None and price >= 1000


def format_price(price):
    """Format price to VND with dots at thousand level"""
    price_num = _to_int(price)
    if price_num is None:
        return str(price)
    return f"{price_num:,}".replace(",", ".")


def _pick_product(items, code=None, name=None):
    """Return the preferred product if present and priced, else the first priced one."""
    priced = [i for i in items if _is_valid_price(i['buy_price']) and _is_valid_price(i['sell_price'])]
    for item in priced:
        if (code and item.get('code') == code) or (name and item['name'] == name):
            return item
    return priced[0] if priced else None


def _btmh_items_from_api():
    response = requests.post(
        BTMH_GRAPHQL_URL,
        json={"query": BTMH_GOLD_RATES_QUERY},
        headers=HTTP_HEADERS,
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get('errors'):
        raise ValueError(f"GraphQL errors: {payload['errors']}")
    return [
        {
            'code': item.get('code'),
            'name': item['name'].strip(),
            'buy_price': _to_int(item.get('buy_price')),
            'sell_price': _to_int(item.get('sell_price')),
        }
        for item in payload['data']['goldRates']['items']
    ]


def _btmh_items_from_html(url):
    """Fallback: price cards on the homepage (<h3>name</h3> ... 'Bán ra' / 'Mua vào' + <span>price</span>)."""
    response = requests.get(url, headers=HTTP_HEADERS, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, 'html.parser')

    items = {}
    for title in soup.find_all('h3'):
        prices = {}
        for label in title.parent.find_all('p'):
            text = label.get_text(strip=True)
            if text in ('Mua vào', 'Bán ra'):
                price = label.find_next('span')
                prices[text] = _to_int(price.get_text()) if price else None
        name = title.get_text(strip=True)
        if len(prices) == 2 and name not in items:
            items[name] = {'code': None, 'name': name, 'buy_price': prices['Mua vào'], 'sell_price': prices['Bán ra']}

    if not items:
        raise ValueError("no price cards ('Mua vào'/'Bán ra') found in homepage HTML")
    return list(items.values())


def scrape_gold_price():
    """Return {'type', 'buy_price', 'sell_price'} (prices formatted) or None on failure."""
    try:
        items = _btmh_items_from_api()
    except Exception as e:
        logger.warning("BTMH: GraphQL price API failed (%s); falling back to homepage HTML", e)
        try:
            items = _btmh_items_from_html(SOURCE_URL)
        except Exception:
            logger.exception("BTMH: HTML fallback failed too - site/API structure may have changed")
            return None

    item = _pick_product(items, code=BTMH_PRODUCT_CODE, name=BTMH_PRODUCT_NAME)
    if not item:
        logger.error("BTMH: none of %d products has valid buy/sell prices", len(items))
        return None
    return {
        'type': item['name'],
        'buy_price': format_price(item['buy_price']),
        'sell_price': format_price(item['sell_price']),
    }


def format_update_message(price, now=None):
    now = now or datetime.now()
    return (
        f"📊 *{SOURCE_NAME} Price Update* 📊\n"
        f"Type: {price['type']}\n"
        f"Buy Price: {price['buy_price']} VND\n"
        f"Sell Price: {price['sell_price']} VND\n"
        f"Website: {SOURCE_URL}\n"
        f"\n"
        f"Updated: {now.strftime('%Y-%m-%d %H:%M:%S')}"
    )


def check_and_send_updates(context):
    global previous_price
    price = scrape_gold_price()
    if price is None or price == previous_price:
        return  # scrape failure (already logged) or no change

    context.bot.send_message(
        chat_id=TELEGRAM_CHANNEL_ID,
        text=format_update_message(price),
        parse_mode='Markdown'
    )
    # Only remember the price once it was actually sent, so a failed send is retried next run
    previous_price = price


def main():
    # Initialize the bot
    updater = Updater(TELEGRAM_BOT_TOKEN)

    # Schedule price check every INTERVAL seconds (default 3600 = hourly), first run after 1s
    updater.job_queue.run_repeating(check_and_send_updates, interval=INTERVAL, first=1)

    # Start the bot
    updater.start_polling()
    updater.idle()


if __name__ == "__main__":
    main()
