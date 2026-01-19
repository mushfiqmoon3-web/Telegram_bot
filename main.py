from config import API_KEY, TELEGRAM_BOT_TOKEN, STRIPE_SECRET_KEY, STRIPE_PRICE_ID, STRIPE_SUCCESS_URL, STRIPE_CANCEL_URL, ADMIN_IDS
import stripe
import requests
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import List, Dict, Optional

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes

import user_data
import admin_overrides

# Configure logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Configure Stripe
stripe.api_key = STRIPE_SECRET_KEY

ODDS_API_BASE_URL = "https://api.the-odds-api.com/v4/sports"
PRICE_PER_OUTCOME = 4.99

# In-memory cache for matches (refresh periodically)
matches_cache: Optional[List] = None
cache_time: Optional[datetime] = None
CACHE_DURATION_MINUTES = 30

@dataclass
class BestOutcome:
    market_type: str
    name: str
    price: float
    reasoning: Optional[str] = None

@dataclass
class Match:
    id: str
    sport_key: str
    sport_title: str
    commence_time: datetime
    home_team: str
    away_team: str
    bookmakers: List[Dict]
    best_market_signal: Optional[str] = None
    best_outcome: Optional[BestOutcome] = None

def is_today(date: datetime) -> bool:
    """Check if a datetime is today (same date), handling timezone conversion."""
    # Convert UTC datetime to local timezone for comparison
    if date.tzinfo is None:
        # If no timezone info, assume UTC
        from datetime import timezone
        date = date.replace(tzinfo=timezone.utc)
    
    # Convert to local timezone (or UTC if needed)
    local_date = date.astimezone(tz=None)  # Converts to system local timezone
    today = datetime.now().date()
    
    return local_date.date() == today

def is_upcoming(date: datetime, days_ahead: int = 7) -> bool:
    """Check if a datetime is today or in the next N days."""
    if date.tzinfo is None:
        from datetime import timezone
        date = date.replace(tzinfo=timezone.utc)
    
    local_date = date.astimezone(tz=None)
    today = datetime.now().date()
    max_date = today + timedelta(days=days_ahead)
    
    return today <= local_date.date() <= max_date

def filter_today_matches(matches: List[Match]) -> List[Match]:
    """Filter matches to include today's and upcoming matches (next 7 days)."""
    # Show today's matches first, then upcoming ones
    today_matches = [m for m in matches if is_today(m.commence_time)]
    upcoming_matches = [m for m in matches if is_upcoming(m.commence_time) and not is_today(m.commence_time)]
    
    # Combine: today first, then upcoming
    filtered = today_matches + upcoming_matches
    
    # Debug logging
    if matches:
        sample_match = matches[0]
        from datetime import timezone as tz
        local_time = sample_match.commence_time.astimezone(tz=None) if sample_match.commence_time.tzinfo else sample_match.commence_time
        today = datetime.now().date()
        logger.info(f"Date filtering: Today is {today}, Found {len(today_matches)} today's matches, {len(upcoming_matches)} upcoming matches out of {len(matches)} total")
    
    return filtered

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /start command with inline keyboard."""
    user_id = update.message.from_user.id
    is_user_admin = user_id in ADMIN_IDS
    
    keyboard = [
        [InlineKeyboardButton("🎾 Today's Matches", callback_data='today_matches')],
        [InlineKeyboardButton("🔓 My Subscription", callback_data='my_subscription')]
    ]
    
    # Add admin button if user is admin
    if is_user_admin:
        keyboard.append([InlineKeyboardButton("⚙️ Admin Panel", callback_data='admin_panel')])
    
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    welcome_text = (
        "🎾 Welcome to the Tennis Betting Bot!\n\n"
        "Get professional betting insights for ATP/WTA matches.\n"
        "Each match has one carefully selected best outcome.\n\n"
        "Your first unlock is FREE!"
    )
    
    if is_user_admin:
        welcome_text += "\n\n⚙️ Admin access enabled."
    
    await update.message.reply_text(welcome_text, reply_markup=reply_markup)

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle inline button callbacks."""
    query = update.callback_query
    await query.answer()
    
    user_id = query.from_user.id
    is_user_admin = user_id in ADMIN_IDS
    
    if query.data == 'start':
        keyboard = [
            [InlineKeyboardButton("🎾 Today's Matches", callback_data='today_matches')],
            [InlineKeyboardButton("🔓 My Subscription", callback_data='my_subscription')]
        ]
        if is_user_admin:
            keyboard.append([InlineKeyboardButton("⚙️ Admin Panel", callback_data='admin_panel')])
        
        reply_markup = InlineKeyboardMarkup(keyboard)
        welcome_text = (
            "🎾 Welcome to the Tennis Betting Bot!\n\n"
            "Get professional betting insights for ATP/WTA matches.\n"
            "Each match has one carefully selected best outcome.\n\n"
            "Your first unlock is FREE!"
        )
        if is_user_admin:
            welcome_text += "\n\n⚙️ Admin access enabled."
        await query.edit_message_text(welcome_text, reply_markup=reply_markup)
    elif query.data == 'today_matches':
        await show_today_matches(query, context)
    elif query.data == 'my_subscription':
        await show_my_subscription(query, user_id)
    elif query.data == 'admin_panel':
        if is_user_admin:
            await show_admin_panel(query, user_id)
        else:
            await query.edit_message_text(
                "❌ You are not authorized to access admin panel.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='start')]])
            )
    elif query.data.startswith('admin_'):
        if not is_user_admin:
            await query.edit_message_text(
                "❌ You are not authorized to use admin commands.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='start')]])
            )
            return
        # Handle admin actions
        if query.data == 'admin_list_overrides':
            await show_admin_overrides_list(query)
        elif query.data == 'admin_list_matches':
            await show_admin_matches_list(query)
        elif query.data.startswith('admin_edit_'):
            match_id = query.data.replace('admin_edit_', '')
            await show_admin_edit_match(query, match_id)
        elif query.data.startswith('admin_clear_'):
            match_id = query.data.replace('admin_clear_', '')
            await handle_admin_clear_override(query, match_id)
    elif query.data.startswith('unlock_'):
        match_id = query.data.replace('unlock_', '')
        await handle_unlock_request(query, user_id, match_id)
    elif query.data.startswith('payment_'):
        # Format: payment_<match_id>_<method>
        parts = query.data.split('_')
        if len(parts) >= 3:
            match_id = parts[1]
            payment_method = parts[2]
            await handle_payment_processing(query, user_id, match_id, payment_method)

async def show_today_matches(query, context: ContextTypes.DEFAULT_TYPE):
    """Display today's and upcoming matches with unlock buttons."""
    await query.edit_message_text('🔄 Fetching matches...')
    
    matches = get_today_matches()
    
    if not matches:
        await query.edit_message_text(
            '❌ No matches found for today or the next 7 days. Please check back later.',
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔄 Refresh", callback_data='today_matches')]])
        )
        return
    
    # Show matches one at a time or in groups
    message_text = "🎾 Today's & Upcoming Matches\n\n"
    keyboard_buttons = []
    
    for match in matches[:10]:  # Limit to 10 matches to avoid message size issues
        tournament_display = match.sport_title.replace('Tennis ', '').replace(' (ATP)', '').replace(' (WTA)', '')
        time_str = match.commence_time.strftime('%H:%M')
        
        message_text += (
            f"🎾 {match.home_team} vs {match.away_team}\n"
            f"🏆 {tournament_display}\n"
            f"🕒 {time_str}\n"
            f"📊 {match.best_market_signal or 'Strong market signal detected'}\n\n"
        )
        
        keyboard_buttons.append([InlineKeyboardButton(
            f"🔓 Unlock: {match.home_team} vs {match.away_team}",
            callback_data=f'unlock_{match.id}'
        )])
    
    keyboard_buttons.append([InlineKeyboardButton("🔄 Refresh", callback_data='today_matches')])
    keyboard_buttons.append([InlineKeyboardButton("🔙 Back", callback_data='start')])
    
    reply_markup = InlineKeyboardMarkup(keyboard_buttons)
    await query.edit_message_text(message_text, reply_markup=reply_markup)

async def show_my_subscription(query, user_id: int):
    """Show user's subscription status and unlocked matches."""
    stats = user_data.get_user_stats(user_id)
    is_user_admin = user_id in ADMIN_IDS
    
    text = (
        "🔓 My Unlocks & Status\n\n"
        f"✅ Free outcome used: {'Yes' if stats['used_free_outcome'] else 'No'}\n"
        f"📊 Total unlocks: {stats['unlocked_count']}\n"
        f"💰 Purchased outcomes: {len([p for p in stats['purchases'] if p['payment_method'] != 'free'])}\n\n"
    )
    
    if stats['unlocked_count'] == 0:
        text += "You haven't unlocked any outcomes yet.\n"
        text += "Your first unlock is FREE! 🎉"
    else:
        text += "Unlock more outcomes from Today's Matches."
    
    keyboard = [
        [InlineKeyboardButton("🎾 Today's Matches", callback_data='today_matches')],
        [InlineKeyboardButton("🔙 Back", callback_data='start')]
    ]
    
    # Add admin button if user is admin
    if is_user_admin:
        keyboard.insert(1, [InlineKeyboardButton("⚙️ Admin Panel", callback_data='admin_panel')])
    
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.edit_message_text(text, reply_markup=reply_markup)

async def show_admin_panel(query, user_id: int):
    """Show admin control panel."""
    text = (
        "⚙️ Admin Control Panel\n\n"
        "Manage match outcomes and view statistics.\n\n"
        "Select an option below:"
    )
    
    keyboard = [
        [InlineKeyboardButton("📋 List All Overrides", callback_data='admin_list_overrides')],
        [InlineKeyboardButton("🎾 List Today's Matches", callback_data='admin_list_matches')],
        [InlineKeyboardButton("🔙 Back to Main Menu", callback_data='start')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.edit_message_text(text, reply_markup=reply_markup)


async def show_admin_overrides_list(query):
    """Show list of all admin overrides with edit/clear buttons."""
    overrides = admin_overrides.list_all_overrides()
    
    # Add timestamp to make message unique
    from datetime import datetime as dt
    current_time = dt.now().strftime('%H:%M:%S')
    
    if not overrides:
        text = f"ℹ️ No admin overrides set.\n\nUse 'List Today's Matches' to set overrides for specific matches.\n\n🕒 Updated: {current_time}"
        keyboard = [
            [InlineKeyboardButton("🎾 List Today's Matches", callback_data='admin_list_matches')],
            [InlineKeyboardButton("🔙 Back to Admin Panel", callback_data='admin_panel')]
        ]
    else:
        text = f"📋 Current Admin Overrides:\n\n"
        keyboard = []
        
        for match_id, override in list(overrides.items())[:10]:  # Limit to 10
            # Shortened match ID for display
            short_id = match_id[:8] + "..."
            text += (
                f"🎾 Match: {short_id}\n"
                f"  Market: {override['market_type']}\n"
                f"  Outcome: {override['name']}\n"
                f"  Price: {override['price']}\n\n"
            )
            keyboard.append([
                InlineKeyboardButton(f"✏️ Edit {short_id}", callback_data=f'admin_edit_{match_id}'),
                InlineKeyboardButton(f"🗑️ Clear", callback_data=f'admin_clear_{match_id}')
            ])
        
        text += f"🕒 Updated: {current_time}"
        keyboard.append([InlineKeyboardButton("🔄 Refresh", callback_data='admin_list_overrides')])
        keyboard.append([InlineKeyboardButton("🔙 Back to Admin Panel", callback_data='admin_panel')])
    
    reply_markup = InlineKeyboardMarkup(keyboard)
    await query.edit_message_text(text, reply_markup=reply_markup)


async def show_admin_matches_list(query):
    """Show list of today's matches for admin to set overrides."""
    matches = get_today_matches()
    
    if not matches:
        text = "❌ No matches found for today or upcoming days."
        keyboard = [[InlineKeyboardButton("🔙 Back to Admin Panel", callback_data='admin_panel')]]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(text, reply_markup=reply_markup)
        return
    
    # Add timestamp to make message unique each time
    from datetime import datetime as dt
    current_time = dt.now().strftime('%H:%M:%S')
    
    text = f"🎾 Today's Matches (Admin View)\n\nSelect a match to set/edit outcome:\n\n"
    keyboard = []
    
    for match in matches[:10]:  # Limit to 10
        short_id = match.id[:8] + "..."
        time_str = match.commence_time.strftime('%H:%M')
        
        # Check if override exists
        override = admin_overrides.get_override(match.id)
        override_marker = " ✅" if override else ""
        
        text += f"{time_str} - {match.home_team} vs {match.away_team}{override_marker}\n"
        
        keyboard.append([InlineKeyboardButton(
            f"✏️ {match.home_team} vs {match.away_team}",
            callback_data=f'admin_edit_{match.id}'
        )])
    
    text += f"\n🕒 Updated: {current_time}"
    
    keyboard.append([InlineKeyboardButton("🔄 Refresh", callback_data='admin_list_matches')])
    keyboard.append([InlineKeyboardButton("🔙 Back to Admin Panel", callback_data='admin_panel')])
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.edit_message_text(text, reply_markup=reply_markup)


async def show_admin_edit_match(query, match_id: str):
    """Show edit interface for a specific match."""
    matches = get_today_matches()
    match = next((m for m in matches if m.id == match_id), None)
    
    if not match:
        text = "❌ Match not found. It may have been removed or expired."
        keyboard = [[InlineKeyboardButton("🔙 Back to Matches", callback_data='admin_list_matches')]]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(text, reply_markup=reply_markup)
        return
    
    override = admin_overrides.get_override(match_id)
    time_str = match.commence_time.strftime('%Y-%m-%d %H:%M')
    
    text = (
        f"✏️ Edit Match Outcome\n\n"
        f"🎾 {match.home_team} vs {match.away_team}\n"
        f"🏆 {match.sport_title.replace('Tennis ', '')}\n"
        f"🕒 {time_str}\n\n"
    )
    
    if match.best_outcome:
        text += (
            f"Current outcome ({'Admin Override' if override else 'Auto-generated'}):\n"
            f"  Market: {match.best_outcome.market_type}\n"
            f"  Outcome: {match.best_outcome.name}\n"
            f"  Price: {match.best_outcome.price:.2f}\n\n"
        )
    
    text += (
        f"Match ID: {match_id}\n\n"
        f"To set a custom outcome, use:\n"
        f"/admin_set_outcome {match_id} | <market> | <name> | <price> | <reasoning>\n\n"
        f"Example:\n"
        f"/admin_set_outcome {match_id} | h2h | {match.home_team} | 2.50 | Strong form"
    )
    
    keyboard = []
    if override:
        keyboard.append([InlineKeyboardButton("🗑️ Clear Override", callback_data=f'admin_clear_{match_id}')])
    keyboard.append([InlineKeyboardButton("🔙 Back to Matches", callback_data='admin_list_matches')])
    
    reply_markup = InlineKeyboardMarkup(keyboard)
    await query.edit_message_text(text, reply_markup=reply_markup)


async def handle_admin_clear_override(query, match_id: str):
    """Handle clearing an admin override."""
    cleared = admin_overrides.clear_override(match_id)
    
    if cleared:
        text = f"✅ Admin override cleared for match {match_id[:12]}...\n\nThe match will now use auto-generated outcome."
    else:
        text = f"ℹ️ No override found for match {match_id[:12]}..."
    
    keyboard = [
        [InlineKeyboardButton("📋 View All Overrides", callback_data='admin_list_overrides')],
        [InlineKeyboardButton("🎾 Back to Matches", callback_data='admin_list_matches')],
        [InlineKeyboardButton("🔙 Admin Panel", callback_data='admin_panel')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.edit_message_text(text, reply_markup=reply_markup)


async def handle_unlock_request(query, user_id: int, match_id: str):
    """Handle unlock request - check if free or needs payment."""
    if user_data.has_unlocked_match(user_id, match_id):
        await show_unlocked_outcome(query, user_id, match_id)
        return
    
    matches = get_today_matches()
    match = next((m for m in matches if m.id == match_id), None)
    
    if not match:
        await query.edit_message_text(
            '❌ Match not found. Please try refreshing the matches.',
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='today_matches')]])
        )
        return
    
    # Check if user has free outcome available
    has_free = not user_data.has_used_free_outcome(user_id)
    
    if has_free:
        # Unlock for free
        user_data.unlock_match(user_id, match_id, 'free')
        user_data.mark_free_outcome_used(user_id)
        await show_unlocked_outcome(query, user_id, match_id)
    else:
        # Show payment options
        await show_payment_options(query, match, match_id)

async def show_payment_options(query, match: Match, match_id: str):
    """Show payment options for unlocking a match."""
    text = (
        f"💰 Unlock Outcome\n\n"
        f"🎾 {match.home_team} vs {match.away_team}\n"
        f"🏆 {match.sport_title.replace('Tennis ', '')}\n\n"
        f"Price: €{PRICE_PER_OUTCOME}\n\n"
        f"Choose payment method:"
    )
    
    keyboard = [
        [InlineKeyboardButton("💳 Pay with Stripe", callback_data=f'payment_{match_id}_stripe')],
        [InlineKeyboardButton("🔙 Cancel", callback_data='today_matches')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.edit_message_text(text, reply_markup=reply_markup)

async def handle_payment_processing(query, user_id: int, match_id: str, payment_method: str):
    """Handle payment processing via Stripe.

    In production, you should:
    - Create a Checkout Session with Stripe
    - Redirect the user to the payment URL
    - Use a webhook to confirm payment and then unlock the outcome

    For this demo implementation, we create a Checkout Session URL (if configured)
    but still unlock the outcome immediately, so the flow works end-to-end.
    """
    if payment_method.lower() != "stripe":
        text = (
            "❌ Unsupported payment method.\n\n"
            "Currently only Stripe payments are supported."
        )
        keyboard = [
            [InlineKeyboardButton("🔙 Back", callback_data='today_matches')]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(text, reply_markup=reply_markup)
        return

    payment_url = None

    # Try to create a Stripe Checkout Session if Stripe is configured
    if STRIPE_SECRET_KEY and STRIPE_PRICE_ID:
        try:
            session = stripe.checkout.Session.create(
                payment_method_types=["card"],
                line_items=[{
                    "price": STRIPE_PRICE_ID,
                    "quantity": 1,
                }],
                mode="payment",
                success_url=f"{STRIPE_SUCCESS_URL}?session_id={{CHECKOUT_SESSION_ID}}",
                cancel_url=STRIPE_CANCEL_URL,
                metadata={
                    "user_id": str(user_id),
                    "match_id": match_id,
                }
            )
            payment_url = session.url
        except Exception as e:
            logger.error(f"Error creating Stripe Checkout Session: {e}")

    # Record unlock immediately for this demo
    user_data.unlock_match(user_id, match_id, "stripe")

    if payment_url:
        payment_text = (
            f"💳 Stripe Payment\n\n"
            f"Amount: €{PRICE_PER_OUTCOME}\n\n"
            f"Please complete your payment using the link below:\n{payment_url}\n\n"
            "For this demo, your outcome has been unlocked immediately.\n"
            "In production, unlock should only happen after Stripe confirms payment via webhook."
        )
    else:
        payment_text = (
            f"💳 Stripe Payment\n\n"
            f"Amount: €{PRICE_PER_OUTCOME}\n\n"
            "Stripe configuration is not fully set up (no valid API key/price ID).\n"
            "For now, the outcome has been unlocked without real charging."
        )

    keyboard = [
        [InlineKeyboardButton("✅ View Outcome", callback_data=f'unlock_{match_id}')],
        [InlineKeyboardButton("🔙 Back", callback_data='today_matches')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await query.edit_message_text(payment_text, reply_markup=reply_markup)

async def show_unlocked_outcome(query, user_id: int, match_id: str):
    """Show the unlocked betting outcome."""
    matches = get_today_matches()
    match = next((m for m in matches if m.id == match_id), None)
    
    if not match or not match.best_outcome:
        await query.edit_message_text(
            '❌ Outcome data not available. Please try refreshing.',
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='today_matches')]])
        )
        return
    
    outcome = match.best_outcome
    
    market_type_display = {
        'h2h': 'Match Winner',
        'spreads': 'Handicap',
        'totals': 'Over/Under'
    }.get(outcome.market_type, outcome.market_type.title())
    
    text = (
        f"✅ UNLOCKED OUTCOME\n\n"
        f"🎾 {match.home_team} vs {match.away_team}\n"
        f"🏆 {match.sport_title.replace('Tennis ', '')}\n"
        f"🕒 {match.commence_time.strftime('%Y-%m-%d %H:%M')}\n\n"
        f"📊 Market: {market_type_display}\n"
        f"🎯 Outcome: {outcome.name}\n"
        f"💰 Odds: {outcome.price:.2f}\n\n"
        f"💡 Reasoning:\n{outcome.reasoning or 'Strong value based on market analysis.'}"
    )
    
    keyboard = [
        [InlineKeyboardButton("🎾 More Matches", callback_data='today_matches')],
        [InlineKeyboardButton("🔙 Back", callback_data='start')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.edit_message_text(text, reply_markup=reply_markup)

def get_today_matches() -> List[Match]:
    """Get today's and upcoming matches with best outcomes, using cache if available."""
    global matches_cache, cache_time
    
    now = datetime.now()
    if matches_cache and cache_time and (now - cache_time).total_seconds() < CACHE_DURATION_MINUTES * 60:
        analyzed = analyze_matches_for_outcomes(matches_cache)
        return filter_today_matches(analyzed)
    
    matches = fetch_tennis_data()
    if not matches:
        matches_cache = None
        cache_time = None
        return []
    
    matches_cache = matches
    cache_time = now
    
    analyzed = analyze_matches_for_outcomes(matches)
    return filter_today_matches(analyzed)

def get_available_sports() -> List[str]:
    """Fetch available sports from The Odds API and filter for active tennis tournaments."""
    try:
        response = requests.get(f"https://api.the-odds-api.com/v4/sports", params={'apiKey': API_KEY})
        response.raise_for_status()
        sports = response.json()
        # Filter for active tennis-related sports (not outrights)
        tennis_sports = [
            sport['key'] for sport in sports 
            if 'tennis' in sport['key'].lower() 
            and sport.get('active', False)
            and not sport.get('has_outrights', False)  # Exclude tournament winner bets
        ]
        logger.info(f"Found {len(tennis_sports)} active tennis tournaments: {tennis_sports}")
        return tennis_sports
    except requests.exceptions.RequestException as e:
        logger.error(f"Error fetching available sports: {e}")
        # Fallback - return empty list to try all tennis keys from the list you provided
        return []

def fetch_tennis_data() -> Optional[List[Match]]:
    """Fetch both ATP and WTA tennis matches from The Odds API."""
    regions = 'eu'
    markets = 'h2h,spreads,totals'
    odds_format = 'decimal'
    date_format = 'iso'

    all_matches = []
    
    # First, try to get available tennis sports
    tennis_sports = get_available_sports()
    
    # If no specific tennis sports found, try generic 'tennis'
    if not tennis_sports:
        tennis_sports = ['tennis']
    
    for sport_key in tennis_sports:
        params = {
            'apiKey': API_KEY,
            'regions': regions,
            'markets': markets,
            'oddsFormat': odds_format,
            'dateFormat': date_format
        }

        try:
            response = requests.get(f"{ODDS_API_BASE_URL}/{sport_key}/odds", params=params)
            response.raise_for_status()
            matches_data = response.json()
            if matches_data:  # Check if response has data
                matches = parse_matches(matches_data)
                if matches:
                    all_matches.extend(matches)
                    logger.info(f"Successfully fetched {len(matches)} matches from {sport_key}")
        except requests.exceptions.HTTPError as e:
            if e.response.status_code == 404:
                logger.warning(f"Sport {sport_key} not found (404), skipping...")
            else:
                logger.error(f"HTTP error fetching {sport_key}: {e}")
            continue
        except requests.exceptions.RequestException as e:
            logger.error(f"Error fetching {sport_key} data from The Odds API: {e}")
            continue
    
    return all_matches if all_matches else None

def _compute_fair_probabilities_from_odds_lists(odds_lists: Dict[str, List[float]]) -> Dict[str, float]:
    """Compute normalized fair probabilities for outcomes from lists of odds.

    odds_lists maps an outcome identifier to a list of decimal odds from different bookmakers.
    We convert odds -> implied probability, average, then normalize so they sum to 1.
    """
    implied_avgs: Dict[str, float] = {}

    for key, prices in odds_lists.items():
        implied_values: List[float] = []
        for price in prices:
            if price and price > 1.0:
                implied_values.append(1.0 / price)
        if not implied_values:
            continue
        implied_avgs[key] = sum(implied_values) / len(implied_values)

    total = sum(implied_avgs.values())
    if total <= 0:
        return {}

    return {key: value / total for key, value in implied_avgs.items()}


def analyze_matches_for_outcomes(matches: List[Match]) -> List[Match]:
    """Analyze matches to determine best outcomes using a simple value/EV model.

    For each match we:
    - Aggregate odds across bookmakers for each market type (h2h, spreads, totals)
    - Estimate fair probabilities from the aggregated odds
    - Compute expected value (EV) for the best available odds per outcome
    - Pick the outcome with the highest positive EV (optionally weighted by market type)
    """
    market_weights = {
        "h2h": 1.0,
        "spreads": 0.9,
        "totals": 0.8,
    }

    for match in matches:
        # Check for admin override first
        override = admin_overrides.get_override(match.id)
        if override:
            match.best_market_signal = "⭐ Expert pick available"
        else:
            match.best_market_signal = "Strong market signal detected"

        best_score = -1.0
        best_outcome_obj: Optional[BestOutcome] = None
        fallback_best_price = 0.0
        fallback_label = ""
        fallback_market_type = ""

        # Aggregate odds for each market type and outcome across bookmakers
        # aggregated_markets[market_key][outcome_id] = {
        #     "name": str,
        #     "point": Optional[float],
        #     "label": str,
        #     "odds_list": List[float],
        # }
        aggregated_markets: Dict[str, Dict[str, Dict]] = {}

        for bookmaker in match.bookmakers:
            for market in bookmaker.get("markets", []):
                market_key = market.get("key")
                if market_key not in ("h2h", "spreads", "totals"):
                    continue

                for outcome in market.get("outcomes", []):
                    price = outcome.get("price")
                    if not price or price <= 1.0:
                        continue

                    name = outcome.get("name", "")
                    point = outcome.get("point")

                    if market_key == "h2h":
                        outcome_id = name
                        label = name
                    else:
                        # Include point in the identifier so different lines are treated separately
                        point_value = point if point is not None else 0
                        outcome_id = f"{name}|{point_value}"
                        if market_key == "spreads":
                            label = f"{name} ({point_value:+})"
                        else:  # totals
                            label = f"{name} {point_value}"

                    market_dict = aggregated_markets.setdefault(market_key, {})
                    entry = market_dict.setdefault(
                        outcome_id,
                        {
                            "name": name,
                            "point": point,
                            "label": label,
                            "odds_list": [],
                        },
                    )
                    entry["odds_list"].append(price)

                    # Track a simple fallback: highest odds outcome across all markets
                    if price > fallback_best_price:
                        fallback_best_price = price
                        fallback_label = label
                        fallback_market_type = market_key

        # For each market type, compute fair probabilities and EV-based scores
        for market_key, outcome_map in aggregated_markets.items():
            if not outcome_map:
                continue

            odds_lists = {key: data["odds_list"] for key, data in outcome_map.items()}
            fair_probs = _compute_fair_probabilities_from_odds_lists(odds_lists)
            if not fair_probs:
                continue

            market_weight = market_weights.get(market_key, 1.0)

            for outcome_id, data in outcome_map.items():
                p_fair = fair_probs.get(outcome_id)
                if not p_fair or p_fair <= 0:
                    continue

                odds_list = data["odds_list"]
                if not odds_list:
                    continue

                best_price = max(odds_list)
                ev = best_price * p_fair - 1.0
                if ev <= 0:
                    # Skip non-positive EV if we only want value plays
                    continue

                score = ev * market_weight
                if score > best_score:
                    best_score = score

                    reasoning = (
                        f"Estimated win probability {p_fair * 100:.1f}% with best odds {best_price:.2f} "
                        f"gives positive expected value (EV ≈ {ev:.2f})."
                    )

                    best_outcome_obj = BestOutcome(
                        market_type=market_key,
                        name=data["label"],
                        price=best_price,
                        reasoning=reasoning,
                    )

        # Update market signal based on EV if no admin override
        if not override:
            if best_score > 0.15:
                match.best_market_signal = "🔥 Very strong value detected"
            elif best_score > 0.08:
                match.best_market_signal = "📈 Good value opportunity"
            elif best_score > 0:
                match.best_market_signal = "✅ Positive value found"
            else:
                match.best_market_signal = "📊 Moderate opportunity"

        if best_outcome_obj:
            match.best_outcome = best_outcome_obj
        elif fallback_label and fallback_best_price > 0:
            # Fallback to a simple highest-odds pick when no positive EV was found
            match.best_outcome = BestOutcome(
                market_type=fallback_market_type,
                name=fallback_label,
                price=fallback_best_price,
                reasoning="Fallback selection based on highest available odds; EV could not be estimated as positive.",
            )

        # Apply admin overrides if they exist
        override = admin_overrides.get_override(match.id)
        if override:
            match.best_outcome = BestOutcome(
                market_type=override["market_type"],
                name=override["name"],
                price=override["price"],
                reasoning=override["reasoning"],
            )

    return matches

def parse_matches(json_data: List[Dict]) -> List[Match]:
    """Parse JSON response from The Odds API into Match objects."""
    matches = []
    for match_data in json_data:
        try:
            commence_time_str = match_data['commence_time'].replace('Z', '+00:00')
            matches.append(Match(
                id=match_data['id'],
                sport_key=match_data['sport_key'],
                sport_title=match_data['sport_title'],
                commence_time=datetime.fromisoformat(commence_time_str),
                home_team=match_data['home_team'],
                away_team=match_data['away_team'],
                bookmakers=match_data.get('bookmakers', [])
            ))
        except (KeyError, ValueError) as e:
            logger.error(f"Error parsing match data: {e}")
            continue
    return matches

def main() -> None:
    """Start the bot."""
    application = Application.builder().token(TELEGRAM_BOT_TOKEN).build()

    async def matches_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /matches command."""
        await update.message.reply_text('🔄 Fetching today\'s matches...')
        
        matches = get_today_matches()
        
        if not matches:
            keyboard = InlineKeyboardMarkup([[InlineKeyboardButton("🔄 Refresh", callback_data='today_matches')]])
            await update.message.reply_text(
                '❌ No matches found for today. Please check back later.',
                reply_markup=keyboard
            )
            return
        
        analyzed_matches = analyze_matches_for_outcomes(matches)
        today_matches = filter_today_matches(analyzed_matches)
        
        if not today_matches:
            keyboard = InlineKeyboardMarkup([[InlineKeyboardButton("🔄 Refresh", callback_data='today_matches')]])
            await update.message.reply_text(
                '❌ No matches with strong market signals found for today.',
                reply_markup=keyboard
            )
            return
        
        message_text = "🎾 Today's Matches\n\n"
        keyboard_buttons = []
        
        for match in today_matches[:10]:
            tournament_display = match.sport_title.replace('Tennis ', '').replace(' (ATP)', '').replace(' (WTA)', '')
            time_str = match.commence_time.strftime('%H:%M')
            
            message_text += (
                f"🎾 {match.home_team} vs {match.away_team}\n"
                f"🏆 {tournament_display}\n"
                f"🕒 {time_str}\n"
                f"📊 {match.best_market_signal or 'Strong market signal detected'}\n\n"
            )
            
            keyboard_buttons.append([InlineKeyboardButton(
                f"🔓 Unlock: {match.home_team} vs {match.away_team}",
                callback_data=f'unlock_{match.id}'
            )])
        
        keyboard_buttons.append([InlineKeyboardButton("🔄 Refresh", callback_data='today_matches')])
        keyboard_buttons.append([InlineKeyboardButton("🔙 Back", callback_data='start')])
        
        reply_markup = InlineKeyboardMarkup(keyboard_buttons)
        await update.message.reply_text(message_text, reply_markup=reply_markup)

    def is_admin(user_id: int) -> bool:
        """Check if user is admin."""
        return user_id in ADMIN_IDS

    async def admin_set_outcome_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Admin command to set custom outcome for a match.
        
        Format: /admin_set_outcome <match_id> | <market_type> | <name> | <price> | <reasoning>
        Example: /admin_set_outcome abc123 | h2h | Player A | 2.50 | Strong value pick
        """
        user_id = update.message.from_user.id
        if not is_admin(user_id):
            await update.message.reply_text("❌ You are not authorized to use admin commands.")
            return

        if not context.args:
            await update.message.reply_text(
                "ℹ️ Usage:\n"
                "/admin_set_outcome <match_id> | <market_type> | <name> | <price> | <reasoning>\n\n"
                "Example:\n"
                "/admin_set_outcome abc123 | h2h | Player A | 2.50 | Strong value pick"
            )
            return

        # Join all args and split by |
        full_text = " ".join(context.args)
        parts = [p.strip() for p in full_text.split("|")]

        if len(parts) != 5:
            await update.message.reply_text(
                "❌ Invalid format. Expected 5 parts separated by |\n\n"
                "Format: <match_id> | <market_type> | <name> | <price> | <reasoning>"
            )
            return

        match_id, market_type, name, price_str, reasoning = parts

        try:
            price = float(price_str)
        except ValueError:
            await update.message.reply_text(f"❌ Invalid price: {price_str}. Must be a number.")
            return

        if price <= 1.0:
            await update.message.reply_text("❌ Price must be greater than 1.0.")
            return

        # Validate market_type
        if market_type not in ("h2h", "spreads", "totals"):
            await update.message.reply_text(
                f"⚠️ Warning: market_type '{market_type}' is not standard (h2h, spreads, totals).\n"
                "Proceeding anyway..."
            )

        admin_overrides.set_override(match_id, market_type, name, price, reasoning)

        await update.message.reply_text(
            f"✅ Admin override set for match {match_id}:\n\n"
            f"Market: {market_type}\n"
            f"Outcome: {name}\n"
            f"Price: {price}\n"
            f"Reasoning: {reasoning}"
        )

    async def admin_clear_outcome_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Admin command to clear custom outcome for a match.
        
        Format: /admin_clear_outcome <match_id>
        """
        user_id = update.message.from_user.id
        if not is_admin(user_id):
            await update.message.reply_text("❌ You are not authorized to use admin commands.")
            return

        if not context.args or len(context.args) != 1:
            await update.message.reply_text(
                "ℹ️ Usage: /admin_clear_outcome <match_id>\n\n"
                "Example: /admin_clear_outcome abc123"
            )
            return

        match_id = context.args[0]
        cleared = admin_overrides.clear_override(match_id)

        if cleared:
            await update.message.reply_text(f"✅ Admin override cleared for match {match_id}.")
        else:
            await update.message.reply_text(f"ℹ️ No override found for match {match_id}.")

    async def admin_list_overrides_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Admin command to list all custom outcomes."""
        user_id = update.message.from_user.id
        if not is_admin(user_id):
            await update.message.reply_text("❌ You are not authorized to use admin commands.")
            return

        overrides = admin_overrides.list_all_overrides()
        if not overrides:
            await update.message.reply_text("ℹ️ No admin overrides set.")
            return

        text = "📋 Admin Overrides:\n\n"
        for match_id, override in overrides.items():
            text += (
                f"Match ID: {match_id}\n"
                f"  Market: {override['market_type']}\n"
                f"  Outcome: {override['name']}\n"
                f"  Price: {override['price']}\n"
                f"  Reasoning: {override['reasoning']}\n\n"
            )

        # Split into multiple messages if too long (Telegram limit ~4096 chars)
        if len(text) > 4000:
            chunks = [text[i:i+4000] for i in range(0, len(text), 4000)]
            for chunk in chunks:
                await update.message.reply_text(chunk)
        else:
            await update.message.reply_text(text)

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("matches", matches_command))
    application.add_handler(CommandHandler("admin_set_outcome", admin_set_outcome_command))
    application.add_handler(CommandHandler("admin_clear_outcome", admin_clear_outcome_command))
    application.add_handler(CommandHandler("admin_list_overrides", admin_list_overrides_command))
    application.add_handler(CallbackQueryHandler(button_handler))

    logger.info("Bot is starting...")
    try:
        application.run_polling(allowed_updates=Update.ALL_TYPES)
    except Exception as e:
        logger.error(f"Bot error: {e}")
        raise

if __name__ == "__main__":
    main()
