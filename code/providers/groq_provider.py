"""Groq adapter (OpenAI-compatible endpoint). Key: GROQ_API_KEY.

Models: GROQ_TEXT_MODEL and GROQ_VISION_MODEL from the environment or .env replace the placeholders in
models.json["groq"]. The vision model is usable only when the caller passes vision_confirmed=True after checking
the id against the live model list.
"""
from .base import OpenAICompatibleProvider


class GroqProvider(OpenAICompatibleProvider):
    name = "groq"
    env_var = "GROQ_API_KEY"
    base_url = "https://api.groq.com/openai/v1"
    model_env = {"text": "GROQ_TEXT_MODEL", "vision": "GROQ_VISION_MODEL"}
