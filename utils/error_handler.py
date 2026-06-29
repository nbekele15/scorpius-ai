import time
from utils.logger import get_logger

logger = get_logger(__name__)

def retry(max_attempts: int = 3, delay: int = 2):
    """
    Automatically retries a function if it fails.
    max_attempts = how many times to try
    delay = seconds to wait between tries
    """
    def decorator(func):
        def wrapper(*args, **kwargs):
            for attempt in range(max_attempts):
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    if attempt < max_attempts - 1:
                        logger.warning(
                            f"Attempt {attempt + 1} failed for "
                            f"{func.__name__}: {e}. Retrying in {delay}s..."
                        )
                        time.sleep(delay)
                    else:
                        logger.error(
                            f"All {max_attempts} attempts failed "
                            f"for {func.__name__}: {e}"
                        )
                        raise
        return wrapper
    return decorator