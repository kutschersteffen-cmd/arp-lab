"""Review decision on one item (spec state-model-tests R1..R7): the first, second and resolution rounds of a `value`
item, decided by two analysts and two approvers. Pure functions, no database: the rows are folded by `item_state`
and each request goes through `_step`, which names the round or refuses with a DecisionError."""

from __future__ import annotations

import copy

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test

from arp.api.auth import Principal
from arp.core.review_state import agrees, item_state
from arp.review.decide import DecisionError, _step
from arp.schemas.review import ItemDecisionRequest

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

A = Principal(user_id="A", name="A", role="analyst")
B = Principal(user_id="B", name="B", role="analyst")
C = Principal(user_id="C", name="C", role="approver")
D = Principal(user_id="D", name="D", role="approver")
STATES = {"pending", "first_done", "second_done", "disagreed", "final"}


class ReviewItemMachine(RuleBasedStateMachine):
    def __init__(self) -> None:
        super().__init__()
        self.rows: list[dict] = []

    def folded(self):
        return item_state(self.rows, cosigned_at=set(), cosign_required=set())

    @rule(
        person=st.sampled_from([A, B, C, D]),
        decision=st.sampled_from(["approve", "reject", "escalate", "correct"]),
        value=st.sampled_from([1, 2]),
        second_required=st.booleans(),
    )
    def decide(self, person, decision, value, second_required):
        corrected = {"value": value} if decision == "correct" else None
        state = self.folded()
        before = copy.deepcopy(state)
        step, refusal = None, None
        try:
            step = _step(state, ItemDecisionRequest(decision=decision, corrected_value=corrected), person)
        except DecisionError as error:
            refusal = error
        assert state == before or "R7" in KNOWN_BROKEN, "R7: _step changed the item state it was given"
        if refusal is not None:
            assert refusal.status in (403, 409, 422) or "R7" in KNOWN_BROKEN, f"R7: a refusal with status {refusal.status}"
        if state.state == "pending" and state.escalated and person.role == "analyst":
            assert refusal is not None and refusal.status == 403 or "R6" in KNOWN_BROKEN, f"R6: analyst {person.user_id} decided an escalated item"
        if refusal is not None:
            return
        if step == "resolution":
            reviewers = {state.first["user_id"], state.second["user_id"]}
            assert person.role == "approver" and person.user_id not in reviewers or "R5" in KNOWN_BROKEN, f"R5: {person.user_id} resolved the disagreement"
        self.rows.append({
            "step": step, "user_id": person.user_id, "decision": decision, "corrected_value": corrected,
            "second_required": second_required if step == "first" else False,
        })

    @invariant()
    def r1_state_is_one_of_five(self):
        assert self.folded().state in STATES or "R1" in KNOWN_BROKEN, f"R1: state {self.folded().state}"

    @invariant()
    def r2_second_reviewer_differs(self):
        s = self.folded()
        assert s.state != "second_done" or s.second["user_id"] != s.first["user_id"] or "R2" in KNOWN_BROKEN, "R2: the first reviewer also gave the second review"

    @invariant()
    def r3_second_done_means_agreement(self):
        s = self.folded()
        assert s.state != "second_done" or (agrees(s.first, s.second) and s.effective is s.first) or "R3" in KNOWN_BROKEN, "R3: second_done without agreement"

    @invariant()
    def r4_disagreed_has_no_effective_row(self):
        s = self.folded()
        assert s.state != "disagreed" or s.effective is None or "R4" in KNOWN_BROKEN, "R4: a disagreed item has an effective row"


def test_review_item():
    run_state_machine_as_test(ReviewItemMachine, settings=settings.get_profile("state-models"))
