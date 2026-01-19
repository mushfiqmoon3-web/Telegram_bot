import os
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# The Odds API
API_KEY = os.getenv("ODDS_API_KEY", "0cb0c80596f7da8052f769ce56f47a1a")

# Telegram Bot
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "8439520549:AAGEOUSJvdtF7iUcJUJTRYuRovB4-flChcM")

# Stripe payment configuration
STRIPE_SECRET_KEY = os.getenv("STRIPE_SECRET_KEY", "")
STRIPE_PRICE_ID = os.getenv("STRIPE_PRICE_ID", "")
STRIPE_SUCCESS_URL = os.getenv("STRIPE_SUCCESS_URL", "https://yourdomain.com/stripe/success")
STRIPE_CANCEL_URL = os.getenv("STRIPE_CANCEL_URL", "https://yourdomain.com/stripe/cancel")

# Admin user IDs (comma-separated in .env, or hardcoded list here)
ADMIN_IDS_STR = os.getenv("ADMIN_IDS", "")
if ADMIN_IDS_STR:
    ADMIN_IDS = [int(uid.strip()) for uid in ADMIN_IDS_STR.split(",") if uid.strip().isdigit()]
else:
    ADMIN_IDS = []  # Set your admin Telegram user IDs here if not using .env
