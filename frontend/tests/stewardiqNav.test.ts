// Spec stewardiq-navigation-design D4: StewardIQ row, More and #63 redirects, for the pages on main.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { WORKSPACES } from "../src/lib/processes.ts";
import { redirectHash } from "../src/lib/nav.ts";

const read = (p: string) => readFileSync(new URL(p, import.meta.url), "utf8");
const app = read("../src/App.tsx");
const tabsBlock = app.slice(app.indexOf("const TABS = ["), app.indexOf("] as const", app.indexOf("const TABS = [")));
const TAB_IDS = new Set([...tabsBlock.matchAll(/\{ id: "([^"]+)"/g)].map((m) => m[1]));
const common = read("../src/pages/steward/common.tsx");
const stageBlock = common.slice(common.indexOf("export const STAGE_TABS = ["), common.indexOf("] as const", common.indexOf("STAGE_TABS")));
const STAGES = [...stageBlock.matchAll(/\{ id: "([^"]+)", label: "([^"]+)"/g)].map((m) => ({ id: m[1], label: m[2] }));
const STAGE_IDS = new Set(STAGES.map((s) => s.id));

// D1, in order: address, label, present when, D3 old address and where it lands.
const D1: { href: string; label: string; present: boolean; old?: [string, string] }[] = [
  { href: "#/portfolioMonitor", label: "Portfolio Monitor", present: TAB_IDS.has("portfolioMonitor"), old: ["#/stewardiq/monitor", "#/portfolioMonitor"] },
  { href: "#/triage", label: "Triage Inbox", present: TAB_IDS.has("triage"), old: ["#/stewardiq/triage", "#/triage"] },
  { href: "#/selection", label: "Selection Workbench", present: TAB_IDS.has("selection"), old: ["#/stewardiq/selection", "#/selection"] },
  { href: "#/issuerWarRoom", label: "Issuer War-Room", present: TAB_IDS.has("issuerWarRoom"), old: ["#/stewardiq/war-room/abc", "#/issuerWarRoom/abc"] },
  { href: "#/stewardship/mandates", label: "Client overlay", present: STAGE_IDS.has("mandates"), old: ["#/stewardiq/overlay/nordic", "#/stewardship/mandates/nordic"] },
  { href: "#/stewardship/reporting", label: "Reporting", present: STAGE_IDS.has("reporting"), old: ["#/stewardiq/reporting", "#/stewardship/reporting"] },
  { href: "#/stewardship/workbench", label: "Priority worklist", present: true },
  { href: "#/stewardship/drafting", label: "Drafting", present: true },
  { href: "#/engagement", label: "Engagement", present: true },
  { href: "#/rfp", label: "RFP Answers", present: true },
];
const present = D1.filter((e) => e.present);
const steward = WORKSPACES.find((w) => w.id === "stewardiq")!;

test("StewardIQ screens, row and More are the present D1 entries in D1 order (AC-3)", () => {
  assert.deepEqual(steward.screens, present.map((e) => [e.href, e.label]));
  assert.deepEqual(steward.row, D1.slice(0, 7).filter((e) => e.present).map((e) => e.href));
  assert.deepEqual(steward.more, D1.slice(7).map((e) => e.href));
});

test("every StewardIQ screen names a TABS id, or a STAGE_TABS id under #/stewardship (AC-4)", () => {
  for (const [href] of steward.screens) {
    const [first, second] = href.slice(2).split("/");
    assert.ok(TAB_IDS.has(first), href);
    if (first === "stewardship") assert.ok(STAGE_IDS.has(second), href);
  }
});

test("#63 addresses of present pages redirect, keeping the rest of the path (AC-6, AC-7, AC-8)", () => {
  const war = D1[3];
  if (war.present) {
    assert.equal(redirectHash("#/stewardiq/war-room/abc"), "#/issuerWarRoom/abc");
    assert.equal(redirectHash("#/stewardiq/war-room"), "#/issuerWarRoom");
  }
  const cases: [number, string, string][] = [
    [0, "#/stewardiq/monitor", "#/portfolioMonitor"],
    [0, "#/stewardiq/monitor/x", "#/portfolioMonitor"],
    [1, "#/stewardiq/triage", "#/triage"],
    [2, "#/stewardiq/selection", "#/selection"],
    [5, "#/stewardiq/reporting", "#/stewardship/reporting"],
    [4, "#/stewardiq/overlay/nordic", "#/stewardship/mandates/nordic"],
    [4, "#/stewardiq/overlay", "#/stewardship/mandates"],
  ];
  for (const [i, from, to] of cases) if (D1[i].present) assert.equal(redirectHash(from), to, from);
  assert.equal(redirectHash("#/stewardiq"), null);
});

test("an absent page is neither linked nor redirected to (AC-9, AC-10)", () => {
  for (const e of D1.filter((x) => !x.present)) {
    assert.ok(!steward.screens.some(([h]) => h === e.href), e.href);
    assert.ok(!(steward.row ?? []).includes(e.href), e.href);
    assert.ok(!(steward.more ?? []).includes(e.href), e.href);
    assert.equal(redirectHash(e.old![0]), null, e.old![0]);
  }
});

// Copied from main when this slice branched off (AC-21).
const OTHERS: Record<string, { screens: [string, string][]; row?: string[]; more?: string[] }> = {
  "argus": {
    "screens": [
      [
        "#/argus/new",
        "New extraction"
      ],
      [
        "#/argusWalkthrough",
        "Walkthrough"
      ]
    ],
    "row": [
      "#/argus/new"
    ]
  },
  "transitionIntel": {
    "screens": [
      [
        "#/transition/plans",
        "Plan Analysis"
      ],
      [
        "#/transition/pathways",
        "Policies & Pathways"
      ],
      [
        "#/transition/indicators",
        "Plan Indicators"
      ],
      [
        "#/transition/evidence",
        "Evidence & Action-Barriers"
      ],
      [
        "#/transition/scorecard",
        "Scorecard"
      ],
      [
        "#/transition/assessments",
        "Assessments & Rankings"
      ],
      [
        "#/transition/schemas",
        "Extraction Schemas"
      ],
      [
        "#/portfolio-monitoring",
        "Risk Monitoring"
      ],
      [
        "#/transitionBarrier",
        "Transition Barriers"
      ],
      [
        "#/argus/new/transition_plan",
        "Transition Plans"
      ]
    ],
    "row": [
      "#/transition/plans",
      "#/transition/pathways",
      "#/transition/indicators",
      "#/transition/evidence",
      "#/transition/scorecard",
      "#/transition/assessments",
      "#/transition/schemas"
    ],
    "more": [
      "#/portfolio-monitoring"
    ]
  },
  "rdLab": {
    "screens": [
      ["#/designStrategy", "Build a thematic universe"],
      ["#/themes", "Themes"],
      ["#/emergingThemes", "Theme Radar"],
      ["#/theme", "Theme Builder"],
      ["#/argus/desk", "Research Desk"],
      ["#/taxonomy", "Taxonomies"],
      ["#/valueChain", "Value Chain Explorer"]
    ],
    "row": ["#/emergingThemes", "#/theme", "#/argus/desk", "#/taxonomy"],
    "more": ["#/themes", "#/designStrategy", "#/valueChain"]
  },
  "dataHub": {
    "screens": [
      [
        "#/feeds",
        "Feeds"
      ],
      [
        "#/issues",
        "Issues"
      ],
      [
        "#/smartSearch",
        "Smart Search"
      ],
      [
        "#/outputs",
        "Outputs"
      ],
      [
        "#/securityMaster",
        "Security Master"
      ],
      [
        "#/library",
        "Data Library"
      ],
      [
        "#/search",
        "Search"
      ]
    ],
    "row": [
      "#/feeds",
      "#/issues",
      "#/library",
      "#/outputs",
      "#/securityMaster"
    ]
  }
};

test("the other workspaces' screens, row and More are unchanged (AC-21)", () => {
  const actual = Object.fromEntries(
    WORKSPACES.filter((w) => w.id !== "stewardiq").map((w) => [w.id, { screens: w.screens, row: w.row, more: w.more }]),
  );
  assert.deepEqual(JSON.parse(JSON.stringify(actual)), OTHERS);
});

test("STAGE_TABS and the engage step labels keep their names (AC-22)", () => {
  const expected = ["Workbench", "Drafting", ...(STAGE_IDS.has("mandates") ? ["Client overlay"] : []), ...(STAGE_IDS.has("reporting") ? ["Reporting"] : [])];
  assert.deepEqual(STAGES.map((s) => s.label), expected);
  const engage = steward.processes.find((p) => p.id === "engage")!;
  assert.deepEqual(engage.steps.map((s) => s.label), ["Workbench", "Engagement", "Drafting"]);
});
