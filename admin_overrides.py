"""
Admin overrides storage for manually setting best outcomes on matches.
Uses a simple JSON file. In production, consider using a database.
"""
import json
import os
import logging
from typing import Dict, Optional

logger = logging.getLogger(__name__)

ADMIN_OVERRIDES_FILE = "admin_overrides.json"


def load_overrides() -> Dict:
    """Load admin overrides from JSON file."""
    if os.path.exists(ADMIN_OVERRIDES_FILE):
        try:
            with open(ADMIN_OVERRIDES_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError) as e:
            logger.error(f"Error loading admin overrides: {e}")
            return {}
    return {}


def save_overrides(data: Dict) -> None:
    """Save admin overrides to JSON file."""
    try:
        with open(ADMIN_OVERRIDES_FILE, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    except IOError as e:
        logger.error(f"Error saving admin overrides: {e}")
        raise


def get_override(match_id: str) -> Optional[Dict]:
    """Get admin override for a specific match_id.
    
    Returns:
        Dict with keys: market_type, name, price, reasoning
        or None if no override exists.
    """
    data = load_overrides()
    return data.get(match_id)


def set_override(match_id: str, market_type: str, name: str, price: float, reasoning: str) -> None:
    """Set an admin override for a match."""
    data = load_overrides()
    data[match_id] = {
        "market_type": market_type,
        "name": name,
        "price": price,
        "reasoning": reasoning,
    }
    save_overrides(data)


def clear_override(match_id: str) -> bool:
    """Clear admin override for a match.
    
    Returns:
        True if override was cleared, False if it didn't exist.
    """
    data = load_overrides()
    if match_id in data:
        del data[match_id]
        save_overrides(data)
        return True
    return False


def list_all_overrides() -> Dict:
    """Return all admin overrides (match_id -> override dict)."""
    return load_overrides()
