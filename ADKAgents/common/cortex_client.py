import os


def build_cortex_litellm_model() -> str:
    """Return the model identifier used by the Cortex-style agents."""
    return os.getenv("CORTEX_MODEL", "gemini-2.5-flash")
