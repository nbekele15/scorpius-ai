import json
import os
from datetime import datetime
from utils.logger import get_logger

logger = get_logger(__name__)

AUDIT_LOG_PATH = "logs/audit_log.jsonl"


class SafeEncoder(json.JSONEncoder):
    """Handles Python types that standard JSON can't serialize."""
    def default(self, obj):
        if isinstance(obj, bool):
            return str(obj)
        if isinstance(obj, float):
            return round(obj, 4)
        return str(obj)


def log_analysis(ticker: str, data_used: dict, analysis: str):
    """
    Records every analysis the system produces.
    Compliance trail — what data was used, what Claude said, when.
    """
    os.makedirs("logs", exist_ok=True)

    entry = {
        "timestamp": datetime.now().isoformat(),
        "ticker": ticker,
        "data_used": data_used,
        "analysis": analysis,
    }

    with open(AUDIT_LOG_PATH, "a") as f:
        f.write(json.dumps(entry, cls=SafeEncoder) + "\n")

    logger.info(f"Audit log entry written for {ticker}")