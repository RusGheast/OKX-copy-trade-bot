import os
from dotenv import load_dotenv

load_dotenv()

# OKX API Keys
MASTER_API_KEY = os.getenv('MASTER_API_KEY')
MASTER_API_SECRET = os.getenv('MASTER_API_SECRET')
MASTER_API_PASSPHRASE = os.getenv('MASTER_API_PASSPHRASE')

FOLLOWER_API_KEY = os.getenv('FOLLOWER_API_KEY')
FOLLOWER_API_SECRET = os.getenv('FOLLOWER_API_SECRET')
FOLLOWER_API_PASSPHRASE = os.getenv('FOLLOWER_API_PASSPHRASE')

# Telegram Bot
TELEGRAM_BOT_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')
TELEGRAM_LOG_CHAT_ID = os.getenv('TELEGRAM_LOG_CHAT_ID')
TELEGRAM_ADMIN_CHAT_ID = os.getenv('TELEGRAM_ADMIN_CHAT_ID')

# Settings
CHECK_INTERVAL = int(os.getenv('CHECK_INTERVAL', '10'))
HISTORY_LOOKBACK_MINUTES = int(os.getenv('HISTORY_LOOKBACK_MINUTES', '5'))

# Демо-режим
DEMO_MODE = os.getenv('DEMO_MODE', 'true').lower() == 'true'

# Домен для демо и реальной торговли
OKX_DOMAIN = 'okx.com'