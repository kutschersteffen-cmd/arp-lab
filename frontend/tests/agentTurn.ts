// A stored agent turn for the Ask ARP panel tests.
import type { AgentTurn } from "../src/types";

export const turn = (over: Partial<AgentTurn> = {}): AgentTurn => ({
  turn_id: "u1", thread_id: "T", route: "read", capability: "query_transition_plan", question: "Q?", standalone_question: "Q?", reason: "R1", status: "done",
  result: { answer_text: "Seven companies." }, error: null, exploration_id: null, desk_chat_id: null, desk_turn_id: null, plan_id: null, refine_turn_id: null, skill: null, ...over,
});
