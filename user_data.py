"""
User data management for tracking free outcomes and purchased unlocks.
Uses a simple JSON file for persistence. In production, consider using a database.
"""
import json
import os
import logging
from typing import Dict, Set, Optional
from datetime import datetime

logger = logging.getLogger(__name__)

USER_DATA_FILE = "user_data.json"

def load_user_data() -> Dict:
    """Load user data from JSON file."""
    if os.path.exists(USER_DATA_FILE):
        try:
            with open(USER_DATA_FILE, 'r') as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError) as e:
            logger.error(f"Error loading user data: {e}")
            return {}
    return {}

def save_user_data(data: Dict) -> None:
    """Save user data to JSON file."""
    try:
        with open(USER_DATA_FILE, 'w') as f:
            json.dump(data, f, indent=2)
    except IOError as e:
        logger.error(f"Error saving user data: {e}")
        raise

def has_used_free_outcome(user_id: int) -> bool:
    """Check if user has already used their free outcome."""
    data = load_user_data()
    return data.get(str(user_id), {}).get('used_free_outcome', False)

def mark_free_outcome_used(user_id: int) -> None:
    """Mark the free outcome as used for a user."""
    data = load_user_data()
    if str(user_id) not in data:
        data[str(user_id)] = {}
    data[str(user_id)]['used_free_outcome'] = True
    data[str(user_id)]['free_outcome_used_at'] = datetime.now().isoformat()
    save_user_data(data)

def has_unlocked_match(user_id: int, match_id: str) -> bool:
    """Check if user has unlocked a specific match."""
    data = load_user_data()
    unlocked_matches = data.get(str(user_id), {}).get('unlocked_matches', [])
    return match_id in unlocked_matches

def unlock_match(user_id: int, match_id: str, payment_method: str = 'free') -> None:
    """Unlock a match for a user."""
    data = load_user_data()
    if str(user_id) not in data:
        data[str(user_id)] = {'unlocked_matches': []}
    if 'unlocked_matches' not in data[str(user_id)]:
        data[str(user_id)]['unlocked_matches'] = []
    
    if match_id not in data[str(user_id)]['unlocked_matches']:
        data[str(user_id)]['unlocked_matches'].append(match_id)
    
    # Track payment info
    if 'purchases' not in data[str(user_id)]:
        data[str(user_id)]['purchases'] = []
    
    data[str(user_id)]['purchases'].append({
        'match_id': match_id,
        'payment_method': payment_method,
        'unlocked_at': datetime.now().isoformat()
    })
    
    save_user_data(data)

def get_user_stats(user_id: int) -> Dict:
    """Get user statistics."""
    data = load_user_data()
    user = data.get(str(user_id), {})
    
    return {
        'used_free_outcome': user.get('used_free_outcome', False),
        'unlocked_count': len(user.get('unlocked_matches', [])),
        'purchases': user.get('purchases', [])
    }

