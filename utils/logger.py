import logging
import os
from datetime import datetime

# Create logs folder if it doesn't exist
os.makedirs("logs", exist_ok=True)

# Log file named by date
log_filename = f"logs/{datetime.now().strftime('%Y-%m-%d')}.log"

# Set up the logger
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    handlers=[
        logging.FileHandler(log_filename),   # saves to file
        logging.StreamHandler()              # prints to terminal
    ]
)

def get_logger(name: str):
    """Call this in any file to get a logger for that module."""
    return logging.getLogger(name)