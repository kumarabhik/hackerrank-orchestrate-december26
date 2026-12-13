"""LLM provider adapters. Keys come from the process environment, or from the repo-root .env as a fallback."""
from .base import (CallCapExceeded, CompletionResult, DiskCache, MissingKeyError, ModelListResult,
                   ModelNotConfiguredError, Provider, ProviderCallError, ProviderError, TokenPacer, Usage, UsageLog,
                   VisionNotSupportedError, cache_key, estimate_tokens, load_models, names_missing, redact_org,
                   retry_after_s)
from .envconfig import EnvConfig, EnvFileError, default_config, parse_dotenv
from .groq_provider import GroqProvider
from .openai_provider import OpenAIProvider

PROVIDERS = {"groq": GroqProvider, "openai": OpenAIProvider}

__all__ = ["Provider", "GroqProvider", "OpenAIProvider", "PROVIDERS", "CompletionResult", "ModelListResult",
           "Usage", "DiskCache", "UsageLog", "cache_key", "load_models", "names_missing", "ProviderError",
           "MissingKeyError", "ModelNotConfiguredError", "VisionNotSupportedError", "CallCapExceeded",
           "ProviderCallError", "EnvConfig", "EnvFileError", "default_config", "parse_dotenv", "TokenPacer",
           "estimate_tokens", "redact_org", "retry_after_s"]
