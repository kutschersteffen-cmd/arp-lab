import { typedApi, unwrap } from "../../../api/typedClient";
import type { S } from "../../../types";
import type { Me } from "../../../lib/reviewKeys";

export type TriageItem = S["TriageItem"];
export type TriageQueue = S["TriageQueue"];
export type TriageTab = "pending" | "ratified";

/** D1's four categories, in the API's order. */
export const CATEGORY_LABELS = ["VOICE L3+ validation", "E6 advocacy outreach", "PM voice capture", "Broken commitment"] as const;

export const triageKey = ["stewardiq", "triage"] as const;

export const triageApi = {
  queue: () => typedApi.GET("/api/stewardship/triage", { params: { query: { status: "all" } } }).then((r) => unwrap(r)),
  ratify: (id: string) =>
    typedApi.POST("/api/stewardship/triage/{item_id}/ratify", { params: { path: { item_id: id } }, body: { comment: "" } }).then((r) => unwrap(r)),
};

/** Why the signed-in user may not ratify this item, or null when they may (D7). */
export function ratifyBlock(item: TriageItem, me: Me | null): string | null {
  if (!me || me.role !== "approver") return "Requires role 'approver'";
  if (item.proposed_by && item.proposed_by.trim().toLowerCase() === me.user_id.trim().toLowerCase()) return "Four-eyes rule: you proposed this item";
  return null;
}

export function visibleItems(items: TriageItem[], tab: TriageTab, category: string): TriageItem[] {
  return items.filter((i) => i.status === tab && (category === "" || i.category_label === category));
}

/** J / K / A, ignored while typing in a form control. */
export function shortcut(key: string, targetTag: string): "next" | "prev" | "ratify" | null {
  if (["INPUT", "SELECT", "TEXTAREA"].includes(targetTag.toUpperCase())) return null;
  const k = key.toLowerCase();
  return k === "j" ? "next" : k === "k" ? "prev" : k === "a" ? "ratify" : null;
}

/** The error's server detail without the `403: ` prefix `unwrap` adds. */
export const errorDetail = (e: unknown) => (e instanceof Error ? e.message : String(e)).replace(/^\d{3}: /, "");
