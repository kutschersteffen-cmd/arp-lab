# Code style: ten rules for code a new developer reads in five minutes

Builders read this before writing code, the simplify stage and reviewers measure the diff against it
(`.claude/skills/factory/SKILL.md`). The review question is fixed: *would a new developer understand this
diff in 5 minutes?* A no is a blocking finding that names the rule below.

These are rules of judgement, not CI gates. No linter fails on them (ruff's `C901`, max 15, stays the only
hard limit). A number such as "40 lines" is a signal to look again, never a reason to cut a function in
two helpers that only exist to make it shorter. They sit on top of ponytail (write the smallest change that
fully works) and the architecture rules in `.claude/CLAUDE.md`.

Python examples come from `backend/arp/`; the same rules apply to `frontend/src/` (one component or hook
per job, flat JSX, props instead of long argument lists). Line numbers drift, so look up the function name.

**Reference domain: `backend/arp/domains/transition/`.** Small modules (13 of 15 under 250 lines; `research.py`
is the exception, do not copy its size) that each open
with a docstring naming what they own, one `public.py` facade, typed errors from `store.py`, logic that takes
its data as arguments. When you start a feature, open `audit.py` and `assessments.py` beside your file and
copy the shape, not the content. The "good" examples below mostly come from there.

## 1. One job per function

A function does one thing you can say in one sentence. A `# --- Ingest ---` style banner inside a function
means a function wants to come out. Split by job, not by length.

- **Bad:** `execute_emerging_themes_run` in `arp/emerging_themes/pipeline.py`: 172 lines, ten parameters,
  and the stages Ingest, Extract, Detect, Synthesize and so on running one after the other under banner
  comments in one body.
- **Good:** `lowest_barrier`, `_tech` and `verdict` in `arp/domains/transition/audit.py`: 5 to 12 lines each,
  each named for the one thing it answers.

## 2. Keep it flat: guard first, return early

Handle the odd cases at the top and return, so the main path reads straight down. Past three levels of
`if`/`for`/`try`, extract the inner part.

- **Bad:** `map_rules` in `arp/research/stock_inference/index_rules.py`: a loop holding an `if`, an
  `if/elif/elif` and a second `if/elif` chain inside that, so matching, dispatching and mutating happen
  in one block.
- **Good:** `verdict` in `arp/domains/transition/audit.py`: one `if ...: return` per case, in the order the
  spec states them, and the happy path is the last line.

## 3. One branch per type is a table or its own function

When code branches on a kind (run type, rating, scheme), put the kinds in a dict or give each its own
function, so adding a kind touches one place.

- **Bad:** `export_run_csv` in `arp/api/routers/runs.py`: one route that builds the CSV for every run type
  with an `if/elif` chain, each branch with its own header list and row loop.
- **Good:** `_RANK` and `BARRIER_TYPES` in `arp/domains/transition/audit.py`: the mapping is data, the code
  reads it.

## 4. Name what it is, not which number it is

A name says what the thing answers. If you need the spec or the file order to decode a name, rename it and
put the spec ID in the docstring.

- **Bad:** `_rule6` and `_rule7` in `arp/transition_data/validation.py`: the reader has to open the rule book
  to learn what they check.
- **Good:** `lowest_barrier` and `abatement_on_l_or_m_tech` in `arp/domains/transition/audit.py`: the name
  is the question, and the docstring of `abatement_on_l_or_m_tech` cites the decision (`D13`) in one line.

## 5. At most five parameters; group the rest

A call with ten arguments hides which ones belong together. Pass a typed object (a dataclass or Pydantic
model) for the group, and keep the signature to what varies per call. Typer and FastAPI parameters that
mirror a command line or a form are the exception.

- **Bad:** `select_relevant_chunks` in `arp/retrieval/select_evidence.py` (18 parameters) and
  `run_thematic_universe` in `arp/research/pipeline.py` (18).
- **Good:** `_tech` in `arp/domains/transition/audit.py` takes five; `CompanyInputs` in
  `arp/domains/transition/inputs.py` carries a company's inputs as one typed value.

## 6. Logic takes data; reading and writing sit at the edge

Put the decision in a function that gets its inputs as arguments and returns a result, and do the store
reads, locks and writes in the thin function that calls it. Then a test needs no database.

- **Bad:** `execute_emerging_themes_run` again: the run store's lock, manifest edit and progress writes sit
  between the steps of the logic.
- **Good:** `lever_rows(inputs, matrix)` in `arp/domains/transition/audit.py` is a pure function of its two
  arguments; `company_audit` accepts the matrix and indicators as arguments and only reads them itself when a
  caller passes none.

## 7. Catch narrowly and fail loudly

Catch the exception you expect, handle it, and let everything else surface. A bare `except Exception` with
`pass` turns a bug into a silent wrong answer. Raise the domain's own error with a message that names the
missing thing.

- **Bad:** `published_at_for` in `arp/db/doc_identity.py`: `except Exception: pass` around the PDF read, so a
  broken parser and an unreadable file look the same. (It is a deliberate best-effort lookup; the narrow
  version catches the `pypdf` error types and lets the rest surface.)
- **Good:** `evidence_audit` in `arp/domains/transition/audit.py` raises `NotFound(f"unknown company {ref}")`, an
  error class that carries `status_code = 404` for the API layer.

## 8. Reuse before you write; one owner per rule

Search for the helper first (wiki, graphify, grep). A rule lives in one module and everyone else imports it.
If you copy a block, you now have two places to fix.

- **Bad:** the validation-retry loop (`for attempt in range(1, max_validation_retries + 2)`) exists in both
  `arp/llm/gemini_client.py` and `arp/llm/langchain_client.py`, each inside a `complete_structured` of
  106 and 183 lines.
- **Good:** the header of `arp/domains/transition/audit.py` says it "owns the D13 lever verdicts; Plan
  Analysis and the company page reuse `lever_rows`", and a test pins that both views return the same
  verdicts (`test_plan_analysis_and_audit_share_lever_verdicts`).

## 9. Comments say why, never what

Write a comment only for what the code cannot show: a decision, a limit, a trap. Banner comments, restating
the line below and commented-out code get deleted. A known shortcut says so: `shortcut: <the limit>, <when to
upgrade>`.

- **Bad:** the `# --- Ingest ---`, `# --- Extract ---` banners in `execute_emerging_themes_run`: they name
  what the code does, and the fix is a function.
- **Good:** `# a later rule for a set field stays unmapped` in `map_rules`: it explains a condition no reader
  could guess.

## 10. A module has one reason to change and says so at the top

Open each module with a docstring: what it owns and what it leaves to others. When a file grows past what a
reader holds in their head (roughly 400 lines), look for the second job inside it and give that its own
module.

- **Bad:** `arp/api/routers/argus.py`: 917 lines and 25 routes, with no header saying what belongs there.
- **Good:** `arp/domains/transition/audit.py`: 128 lines, and a docstring that names its two sections and
  says who reuses its lever verdicts.

## Tests

New logic with a branch, a parser, money or security gets a test that fails when the logic breaks, named as a
sentence about behaviour (`test_lever_verdicts_follow_live_ratings`). One test per behaviour, no test that
only repeats the implementation. Never weaken an existing test to make a change pass.

## When you review

Read the diff once as a new developer would. For each place you stop and re-read, name the file and line,
the rule number above it breaks, and the simpler shape. If you cannot name a rule and a shape, it is not a
finding.
