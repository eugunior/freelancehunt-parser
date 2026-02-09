"""
Configuration file for Freelancehunt Parser.
All frequently changed settings are stored here.
"""

# =============================================================================
# TELEGRAM SETTINGS
# =============================================================================

# Bot token from @BotFather
BOT_TOKEN = ""

# Chat ID for notifications
NOTIFY_CHAT_ID = 392567611


# =============================================================================
# NETWORK SETTINGS
# =============================================================================

# Proxy configuration (format: ip:port:user:pass or ip:port or empty string)
PROXY_STRING = "64.137.96.74:6641:wmnjfcem:49wswkkzvol5"

# User agent for HTTP requests
USER_AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/144.0.0.0 Safari/537.36'


# =============================================================================
# PARSING SETTINGS
# =============================================================================

# Target URL for parsing
TARGET_URL = "https://freelancehunt.com/projects?page=2"

# Check interval in seconds
CHECK_INTERVAL = 60

# Category filter mode: True = allowlist, False = blacklist only
ALLOW_LIST_MODE = False


# =============================================================================
# STORAGE SETTINGS
# =============================================================================

# CSV file for storing projects
CSV_FILE = "projects.csv"


# =============================================================================
# DEBUG SETTINGS
# =============================================================================

# Save HTML response to file for debugging
DEBUG_MODE = False
