import base64
import json
import logging

import requests
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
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

BTMH_URL = "https://baotinmanhhai.vn"

# Last prices sent ({source name: price dict}), to detect changes
previous_prices = {}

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

# PNJ: giavang.pnj.com.vn loads its board from this JSON API (prices in thousand VND per lượng).
PNJ_URL = "https://giavang.pnj.com.vn"
PNJ_API_URL = "https://edge-cf-api.pnj.io/ecom-frontend/v3/get-gold-price"
PNJ_LOCATION = "Hà Nội"
PNJ_PRODUCT_NAME = "PNJ"

# DOJI: banggia.doji.vn loads its board from this API (prices in thousand VND per chỉ). The
# payload is base64(IV[16] + AES-256-CBC ciphertext) with a key hard-coded in the site's JS bundle.
DOJI_URL = "https://banggia.doji.vn/gold-price"
DOJI_API_URL = "https://banggia.doji.vn/api/TablePrice/GetTablePrice"
DOJI_AES_KEY = bytes.fromhex("7a4b8c3d1e9f2a5b6c0d4e8f3a7b1c5d9e2f6a0b4c8d3e7f1a5b9c2d6e0f4a8b")
DOJI_PRODUCT_NAME = "NHẪN TRÒN 9999 HƯNG THỊNH VƯỢNG"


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


def _price_result(name, buy_price, sell_price):
    return {
        'type': name,
        'buy_price': format_price(buy_price),
        'sell_price': format_price(sell_price),
    }


def scrape_btmh_price():
    """Return {'type', 'buy_price', 'sell_price'} (VND/chỉ, formatted) or None on failure."""
    try:
        items = _btmh_items_from_api()
    except Exception as e:
        logger.warning("BTMH: GraphQL price API failed (%s); falling back to homepage HTML", e)
        try:
            items = _btmh_items_from_html(BTMH_URL)
        except Exception:
            logger.exception("BTMH: HTML fallback failed too - site/API structure may have changed")
            return None

    item = _pick_product(items, code=BTMH_PRODUCT_CODE, name=BTMH_PRODUCT_NAME)
    if not item:
        logger.error("BTMH: none of %d products has valid buy/sell prices", len(items))
        return None
    return _price_result(item['name'], item['buy_price'], item['sell_price'])


def scrape_pnj_price():
    """PNJ gold at the Hà Nội location, converted from thousand VND/lượng to VND/chỉ."""
    try:
        response = requests.get(PNJ_API_URL, headers=HTTP_HEADERS, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
        locations = response.json()['locations']
        location = next(loc for loc in locations if loc['name'].strip() == PNJ_LOCATION)
        item = next(g for g in location['gold_type'] if g['name'].strip() == PNJ_PRODUCT_NAME)
        # 1 lượng = 10 chỉ, so thousand VND/lượng * 1000 / 10 = VND/chỉ
        buy_price = _to_int(item['gia_mua']) * 100
        sell_price = _to_int(item['gia_ban']) * 100
    except StopIteration:
        logger.error("PNJ: product %r at %r not found in price API", PNJ_PRODUCT_NAME, PNJ_LOCATION)
        return None
    except Exception:
        logger.exception("PNJ: failed to fetch/parse price API - structure may have changed")
        return None
    if not (_is_valid_price(buy_price) and _is_valid_price(sell_price)):
        logger.error("PNJ: invalid prices buy=%r sell=%r", buy_price, sell_price)
        return None
    return _price_result(f"{PNJ_PRODUCT_NAME} ({PNJ_LOCATION})", buy_price, sell_price)


def _doji_decrypt(data):
    raw = base64.b64decode(data)
    decryptor = Cipher(algorithms.AES(DOJI_AES_KEY), modes.CBC(raw[:16])).decryptor()
    padded = decryptor.update(raw[16:]) + decryptor.finalize()
    unpadder = padding.PKCS7(algorithms.AES.block_size).unpadder()
    return json.loads(unpadder.update(padded) + unpadder.finalize())


def scrape_doji_price():
    """DOJI product price, converted from thousand VND/chỉ to VND/chỉ."""
    try:
        response = requests.get(DOJI_API_URL, headers=HTTP_HEADERS, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
        payload = response.json()
        if not payload.get('status'):
            raise ValueError(f"API returned status={payload.get('status')!r}")
        items = _doji_decrypt(payload['data'])
        item = next(i for i in items if (i.get('materialName') or '').strip() == DOJI_PRODUCT_NAME)
        buy_price = round(float(item['priceDojiBuyIn']) * 1000)
        sell_price = round(float(item['priceDojiSellOut']) * 1000)
    except StopIteration:
        logger.error("DOJI: product %r not found in price API", DOJI_PRODUCT_NAME)
        return None
    except Exception:
        logger.exception("DOJI: failed to fetch/decrypt price API - site/key may have changed")
        return None
    if not (_is_valid_price(buy_price) and _is_valid_price(sell_price)):
        logger.error("DOJI: invalid prices buy=%r sell=%r", buy_price, sell_price)
        return None
    return _price_result(DOJI_PRODUCT_NAME, buy_price, sell_price)


# (name, website, scraper) - all scrapers return prices in VND/chỉ
SOURCES = [
    ('Bao Tin Manh Hai', BTMH_URL, scrape_btmh_price),
    ('PNJ', PNJ_URL, scrape_pnj_price),
    ('DOJI', DOJI_URL, scrape_doji_price),
]


def format_update_message(prices, changed, now=None):
    """prices: {source name: price dict or None}; changed: names whose price changed."""
    now = now or datetime.now()
    lines = ["📊 *Gold Price Update* 📊", ""]
    for name, url, _ in SOURCES:
        price = prices.get(name)
        marker = "🔄 " if name in changed else ""
        if price is None:
            lines.append(f"⚠️ *{name}*: price unavailable")
        else:
            lines += [
                f"{marker}*{name}* - {price['type']}",
                f"Buy: {price['buy_price']} | Sell: {price['sell_price']}",
            ]
        lines += [url, ""]
    lines += ["Unit: VND/chỉ", f"Updated: {now.strftime('%Y-%m-%d %H:%M:%S')}"]
    return "\n".join(lines)


def check_and_send_updates(context):
    prices = {name: scraper() for name, _, scraper in SOURCES}
    changed = [
        name for name, price in prices.items()
        if price is not None and price != previous_prices.get(name)
    ]
    if not changed:
        return  # no change (scrape failures are already logged)

    context.bot.send_message(
        chat_id=TELEGRAM_CHANNEL_ID,
        text=format_update_message(prices, changed),
        parse_mode='Markdown'
    )
    # Only remember prices once they were actually sent, so a failed send is retried next run
    for name in changed:
        previous_prices[name] = prices[name]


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
