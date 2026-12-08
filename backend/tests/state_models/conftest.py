"""One Hypothesis profile for the three workflow models (spec state-model-tests D3)."""

from hypothesis import HealthCheck, Phase, settings

# Derandomized: every run tries the same sequences, so a pass on some code is a pass again on the same code.
settings.register_profile(
    "state-models",
    derandomize=True,
    database=None,
    deadline=None,
    max_examples=60,
    stateful_step_count=20,
    # No `explain` phase: it traces every line of the failing run, which takes minutes once Postgres is involved.
    phases=[phase for phase in Phase if phase is not Phase.explain],
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture],
)
settings.load_profile("state-models")
