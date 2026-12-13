"""OpenAI adapter. Key: OPENAI_API_KEY. Base URL: the openai library default.

STATUS: not yet exercised against the live API. No OPENAI_API_KEY was set when this was written,
and models.json["openai"] holds placeholder entries only.
"""
from .base import OpenAICompatibleProvider


class OpenAIProvider(OpenAICompatibleProvider):
    name = "openai"
    env_var = "OPENAI_API_KEY"
    base_url = None          # use the library default
    exercised = False
