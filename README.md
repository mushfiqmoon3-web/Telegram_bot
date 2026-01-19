# Tennis Betting Telegram Bot

A professional Telegram bot that provides betting insights for ATP/WTA tennis matches. Users can unlock best betting outcomes for matches, with the first unlock being free.

## Features

✅ **Live Tennis Data**
- Connects to The Odds API
- Fetches ATP and WTA matches
- Shows match start times and available markets

✅ **Match Listing**
- Clean list of today's tennis matches
- Shows players, tournament, start time
- "Strong market signal detected" teaser

✅ **Best Outcome Logic**
- Analyzes multiple market types:
  - Match Winner (H2H)
  - Handicaps
  - Over/Under Totals
- Selects one best outcome per match based on value analysis

✅ **Access Control**
- First outcome unlock is FREE
- After that: €4.99 per outcome (one-time payment)
- Tracks user unlocks and purchases

✅ **User Interface**
- Inline buttons (no complex typing)
- "Today's Matches" - Browse available matches
- "Unlock Bet" - Unlock outcomes
- "My Unlocks" - View subscription status

## Setup

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure API Keys

Edit `config.py` and add your credentials:

```python
API_KEY = "your_odds_api_key_here"
TELEGRAM_BOT_TOKEN = "your_telegram_bot_token_here"
```

#### Getting API Keys:

1. **The Odds API Key**: Get from [the-odds-api.com](https://the-odds-api.com/)
   - Sign up for a free account
   - Copy your API key from the dashboard

2. **Telegram Bot Token**: Get from [@BotFather](https://t.me/BotFather) on Telegram
   - Start a chat with @BotFather
   - Use `/newbot` to create a new bot
   - Copy the token provided

### 3. Run the Bot

```bash
python main.py
```

## Usage

1. Start the bot: `/start` or send any message
2. Click **"Today's Matches"** to see available matches
3. Click **"Unlock: Player vs Player"** on any match
4. First unlock is FREE! 🎉
5. Subsequent unlocks require payment (€4.99)

## Payment Integration

The current implementation includes a simplified payment flow that demonstrates the structure. For production use, you'll need to:

1. **Stripe Integration**:
   - Set up Stripe account
   - Install `stripe` package
   - Implement payment intent creation
   - Add webhook handler for payment confirmation

2. **PayPal Integration**:
   - Set up PayPal Business account
   - Install `paypalrestsdk` package
   - Implement payment creation and approval flow

See `handle_payment_processing()` in `main.py` for where to integrate real payment logic.

## File Structure

```
.
├── main.py              # Main bot logic and handlers
├── user_data.py         # User data management (unlocks, purchases)
├── config.py            # Configuration (API keys)
├── requirements.txt     # Python dependencies
├── user_data.json      # User data storage (created automatically)
└── README.md           # This file
```

## Data Storage

User data is stored in `user_data.json`:
- Free outcome usage tracking
- Unlocked matches per user
- Purchase history

For production, consider using a database (PostgreSQL, MongoDB, etc.) instead of JSON files.

## Best Outcome Analysis

The bot analyzes matches across multiple market types:

1. **Match Winner (H2H)**: Looks for value in winner odds
2. **Handicaps**: Analyzes spread value
3. **Totals**: Evaluates over/under value

The algorithm selects the outcome with the best perceived value based on:
- Odds comparison
- Market pricing
- Simple value logic (can be enhanced)

## Notes

- Matches are cached for 30 minutes to reduce API calls
- Only today's matches are shown
- Maximum 10 matches displayed per message (to avoid Telegram limits)

## License

This project is provided as-is for demonstration purposes.

