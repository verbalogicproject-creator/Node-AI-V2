"""Remote provider adapters (offline-mocked, no live calls in this checkpoint).

Each adapter module (``nvidia``, ``anthropic``, ``gemini``, ``openai``) maps the
shared, provider-neutral :class:`node_ai.contracts.GenerationRequest` onto one
remote API and decodes the response into the shared
:class:`node_ai.generation.GenerationResult`. See ``common.py`` for the
injectable HTTP transport, secret loading, capability contract, and shared
error-code vocabulary every adapter reuses.
"""
