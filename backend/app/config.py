"""
Configuration module for UI Navigator.
Loads environment variables and provides typed config access.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

env_path = Path(__file__).parent.parent / ".env"
if env_path.exists():
    load_dotenv(env_path)
else:
    load_dotenv(Path(__file__).parent.parent / ".env.example")


class Settings:
    # Provider switch: "groq" or "gemini"
    AI_PROVIDER: str = os.getenv("AI_PROVIDER", "groq")

    # Groq
    GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "")
    GROQ_MODEL: str = os.getenv("GROQ_MODEL", "llama-3.2-11b-vision-preview")

    # Gemini
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
    GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

    # State change detection: SSIM threshold (0-1). Above this = "no change".
    STATE_CHANGE_THRESHOLD: float = float(
        os.getenv("STATE_CHANGE_THRESHOLD", "0.95")
    )

    # How many consecutive "no change" frames before we force-send to model
    MAX_RETRIES_NO_CHANGE: int = int(os.getenv("MAX_RETRIES_NO_CHANGE", "3"))

    # Safety limit on conversation turns
    MAX_CONVERSATION_TURNS: int = int(os.getenv("MAX_CONVERSATION_TURNS", "50"))


settings = Settings()
