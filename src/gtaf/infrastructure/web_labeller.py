"""Topic-labeller adapters for the web agenda (SPEC-022 §10).

The agenda labels a handful of topics per fit, so the two adapters live here rather than growing the
gateway: :class:`GatewayTopicLabeller` asks a real vendor and :class:`NoLabeller` records that no call was
made, which is a stored ``NULL`` label rather than a guess (FR-16).
"""

from __future__ import annotations

from gtaf.domain.agenda import LABEL_PROMPT_VERSION
from gtaf.domain.llm import estimate_cost
from gtaf.infrastructure.llm_gateway import MAX_OUTPUT_TOKENS, Gateway

PROMPT_TOKEN_CEILING = 4096
"""Upper bound on a label prompt's tokens used for the pre-flight cost ceiling (FR-15).

A label prompt carries ten keywords and three headlines (§10), which is a few hundred tokens; the ceiling
deliberately over-states it so the estimate can only be too high, never too low.
"""


class GatewayTopicLabeller:
    """Label topics through the LLM gateway, costing every call (SPEC-005, SPEC-022 §10)."""

    def __init__(
        self,
        gateway: Gateway,
        *,
        provider: str,
        prompt_version: str = LABEL_PROMPT_VERSION,
    ) -> None:
        """Initialise the labeller.

        Args:
            gateway: The single entry point for LLM calls.
            provider: Provider key to call.
            prompt_version: Version tag; part of the cache key (FR-16).

        Raises:
            ValueError: When the provider has no configured chain, because a labeller that cannot call
                would silently produce unlabelled topics.
        """
        chain = gateway.chain(provider)
        if not chain:
            raise ValueError(f"no model chain configured for provider {provider!r}")
        self._gateway = gateway
        self._provider = provider
        self._prompt_version = prompt_version
        self._chain = chain

    @property
    def model_name(self) -> str:
        """Model id recorded on the run (the chain's first model)."""
        return self._chain[0].model

    @property
    def cost_per_call_usd(self) -> float:
        """Return the worst-case price of one label call at the chain's price (FR-15)."""
        return max(
            estimate_cost(spec, PROMPT_TOKEN_CEILING, MAX_OUTPUT_TOKENS) for spec in self._chain
        )

    def remaining_budget_usd(self) -> float:
        """Return the gateway's remaining monthly budget."""
        return self._gateway.remaining_budget_usd()

    def label(self, prompt: str) -> str | None:
        """Ask the model for a label.

        Args:
            prompt: Fully rendered label prompt.

        Returns:
            The reply text, or None when every model in the chain failed.

        Notes:
            A provider that is rate limited or over its budget is **not** swallowed here: those are run
            level failures, and turning them into a NULL label would hide a spending problem as a data
            gap.
        """
        from gtaf.domain.llm import ProviderUnavailableError

        try:
            response = self._gateway.ask(
                prompt, prompt_version=self._prompt_version, provider=self._provider
            )
        except ProviderUnavailableError:
            return None
        return response.text


class NoLabeller:
    """Record that no labelling was requested: every topic keeps a ``NULL`` label (FR-16)."""

    @property
    def model_name(self) -> str:
        """Placeholder id; no model is called."""
        return "none"

    @property
    def cost_per_call_usd(self) -> float:
        """Zero: nothing is sent."""
        return 0.0

    def remaining_budget_usd(self) -> float:
        """No budget is needed, so nothing constrains the run."""
        return float("inf")

    def label(self, prompt: str) -> str | None:
        """Return None without calling anything."""
        return None
