"""Plan steps with a review gate (spec state-model-tests P1..P6): the real run_plan, claim_plan, cancel_plan and
PlanStore on Postgres. The three steps are stubs the model controls and counts; the second one waits for review."""

from __future__ import annotations

from contextlib import suppress

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test

from arp.orchestration.plan_executor import PlanNotRunnable, Step, cancel_plan, claim_plan, run_plan
from arp.orchestration.plan_store import PlanStore
from tests.test_plan_executor_pg import CHAIN

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

KINDS = {1: "universe_build", 2: "extraction", 3: "report_render"}
GATED_SEQ = 2
STATUSES = {"draft", "approved", "running", "awaiting_review", "done", "failed", "cancelled"}


class Stubs:
    """Three steps that count their `start` and `finish` calls and raise once when told to."""

    def __init__(self) -> None:
        self.starts = {kind: 0 for kind in KINDS.values()}
        self.raise_once: set[tuple[str, str]] = set()  # (kind, "start" | "finish")

    def _maybe_raise(self, kind: str, half: str) -> None:
        if (kind, half) in self.raise_once:
            self.raise_once.remove((kind, half))
            raise RuntimeError(f"{kind} {half} broke")

    def steps(self) -> dict[str, Step]:
        def make(kind: str) -> Step:
            def start(_launch_key, **_params):
                self.starts[kind] += 1
                self._maybe_raise(kind, "start")
                return f"{kind}_{self.starts[kind]}"

            def finish(run_id, **_params):
                self._maybe_raise(kind, "finish")
                result = {"id": run_id, "run_id": run_id, "companies": []}
                return {**result, "gate": True} if kind == KINDS[GATED_SEQ] else result

            return Step(start, finish)

        return {kind: make(kind) for kind in KINDS.values()}


class PlanMachine(RuleBasedStateMachine):
    def __init__(self, dsn) -> None:
        super().__init__()
        self.store = PlanStore(dsn)
        self.plan_id = self.store.create("brief", CHAIN)
        self.store.approve(self.plan_id, "alice")
        self.stubs = Stubs()
        self.steps = self.stubs.steps()
        self.reviewed = False
        self.done_starts: dict[int, int] = {}  # seq -> start count when its call was first seen `done`
        self.awaiting_starts: int | None = None  # start count of the gated call while it waits for review
        self.started_when_cancelled: dict[str, int] | None = None

    def calls(self):
        return {c["seq"]: c for c in self.store.calls(self.plan_id)}

    def after_step(self) -> None:
        """P2 and P3 compare with the last step, so they are checked right after each step."""
        calls = self.calls()
        for seq, call in calls.items():
            starts = self.stubs.starts[KINDS[seq]]
            if call["status"] == "done":
                assert self.done_starts.setdefault(seq, starts) == starts or "P2" in KNOWN_BROKEN, f"P2: step {seq} was started again after it was done"
        gate = calls.get(GATED_SEQ)
        if gate is None or gate["status"] != "awaiting_review":
            self.awaiting_starts = None
            return
        starts = self.stubs.starts[KINDS[GATED_SEQ]]
        assert self.awaiting_starts in (None, starts) or "P3" in KNOWN_BROKEN, f"P3: step {GATED_SEQ} was started again while it waited for review"
        self.awaiting_starts = starts

    @rule()
    def run(self):
        with suppress(PlanNotRunnable):  # a plan that is done, cancelled or not approved is not run again
            run_plan(self.plan_id, self.store, self.steps, lambda _call: self.reviewed, return_at_gate=True)
        self.after_step()

    @rule()
    def review_the_gated_step(self):
        self.reviewed = True

    @rule(kind=st.sampled_from(list(KINDS.values())), half=st.sampled_from(["start", "finish"]))
    def break_next_call(self, kind, half):
        self.stubs.raise_once.add((kind, half))

    @rule()
    def cancel(self):
        try:
            cancel_plan(self.plan_id, self.store)
        except PlanNotRunnable:
            return  # only a running or waiting plan can be cancelled
        self.started_when_cancelled = dict(self.stubs.starts)
        self.after_step()

    @rule()
    def claim(self):
        with suppress(PlanNotRunnable):
            claim_plan(self.store, self.plan_id)
        self.after_step()

    @invariant()
    def p1_status_is_known(self):
        status = self.store.get(self.plan_id)["status"]
        assert status in STATUSES or "P1" in KNOWN_BROKEN, f"P1: status {status}"

    @invariant()
    def p4_nothing_new_starts_after_cancel(self):
        if self.started_when_cancelled is None:
            return
        highest = max((seq for seq, kind in KINDS.items() if self.started_when_cancelled[kind]), default=0)
        late = [seq for seq, kind in KINDS.items() if seq > highest and self.stubs.starts[kind]]
        assert not late or "P4" in KNOWN_BROKEN, f"P4: step {late} started after the plan was cancelled"

    @invariant()
    def p5_no_call_waits_after_cancel(self):
        if self.started_when_cancelled is not None:
            waiting = [seq for seq, call in self.calls().items() if call["status"] == "awaiting_review"]
            assert not waiting or "P5" in KNOWN_BROKEN, f"P5: step {waiting} still awaits review after the cancel"

    @invariant()
    def p6_done_means_all_steps_done(self):
        if self.store.get(self.plan_id)["status"] == "done":
            statuses = [call["status"] for call in self.calls().values()]
            assert statuses == ["done"] * 3 or "P6" in KNOWN_BROKEN, f"P6: the plan is done but its steps are {statuses}"


def test_plan_steps(pg):
    run_state_machine_as_test(lambda: PlanMachine(pg), settings=settings.get_profile("state-models"))
