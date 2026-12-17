import os
from pathlib import Path
from dotenv import load_dotenv

# Force load .env from the project root, regardless of where this is run from
env_path = Path(__file__).resolve().parent / ".env"
load_dotenv(dotenv_path=env_path)

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
MODEL = "claude-sonnet-5-5"

# App settings
APP_NAME = "Financial Research Agent"
VERSION = "0.1.0"

# Validate on startup — catches missing key immediately
if not ANTHROPIC_API_KEY:
    raise ValueError("ANTHROPIC_API_KEY not found in .env file")
