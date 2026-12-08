import { WORKSPACES, stepHref, workspaceOfRoute, type Workspace, type WorkspaceId } from "./processes.ts";

// What the sidebar shows: the current workspace's groups of screens, and which link is the current one.

export type SidebarLink = [href: string, label: string];
export type SidebarGroup = { title: string; links: SidebarLink[] };

/** The order of the workspaces in the sidebar's "Workspaces" list. */
export const SIDEBAR_ORDER: WorkspaceId[] = ["argus", "rdLab", "stewardiq", "transitionIntel", "dataHub"];

/** A workspace's groups: its overview, then one group per process (the screens its steps open), then "More". */
export function sidebarGroups(w: Workspace): SidebarGroup[] {
  const taken = new Set<string>();
  const groups: SidebarGroup[] = [{ title: w.short ?? w.name, links: [[`#/${w.id}`, "Overview"]] }];
  for (const process of w.processes) {
    const links: SidebarLink[] = [];
    for (const step of process.steps) {
      if (step.planned) continue;
      const to = stepHref(step);
      for (const screen of w.screens) {
        if (taken.has(screen[0]) || !(to === screen[0] || to.startsWith(screen[0] + "/"))) continue;
        taken.add(screen[0]);
        links.push(screen);
      }
    }
    if (links.length) groups.push({ title: process.title, links });
  }
  const more = w.screens.filter(([href]) => !taken.has(href));
  if (more.length) groups.push({ title: "More", links: more });
  return groups;
}

/** Argus has fixed groups: its six screens, then the company ledger under Data. */
export const ARGUS_GROUPS: SidebarGroup[] = [
  {
    title: "Argus",
    links: [["#/argus", "Overview"], ["#/argus/new", "New extraction"], ["#/argus/monitor", "Monitor"], ["#/argus/review", "Review"], ["#/argus/inspector", "Inspector"], ["#/argus/desk", "Research Desk"]],
  },
  { title: "Data", links: [["#/argus/ledger", "Company ledger"], ["#/argus/ratings", "Ratings"]] },
];

/** The workspace whose groups the sidebar shows: Argus under `#/argus`, on Home, Needs you and on routes no workspace owns. */
export function sidebarWorkspace(hash: string): Workspace {
  const id = hash.split("/")[1] === "argus" ? "argus" : (workspaceOfRoute(hash) ?? "argus");
  return WORKSPACES.find((w) => w.id === id)!;
}

export const sidebarGroupsFor = (w: Workspace): SidebarGroup[] => (w.id === "argus" ? ARGUS_GROUPS : sidebarGroups(w));

/** The second segments of `#/argus/<segment>` that are screens; any other segment is a flow id. */
export const ARGUS_SCREENS = new Set(["new", "desk", "ledger", "settings", "monitor", "inspector", "review", "ratings"]);

/** The link the hash is on: the longest href the hash equals or extends with `/...`; a flow's own screens count as New extraction. */
export function currentHref(hash: string, hrefs: string[]): string | null {
  const [, tab, second] = hash.split("/");
  if (tab === "argus" && second && !ARGUS_SCREENS.has(second)) return "#/argus/new";
  return hrefs.reduce<string | null>((best, h) => ((hash === h || hash.startsWith(h + "/")) && h.length > (best?.length ?? 0) ? h : best), null);
}
