import type { ReviewItem } from "../types";

/** A review item's title: `<name> · <field id>` for an extraction value, `<name> · <activity name>` for a theme
 * match, else its kind. */
export function itemTitle(item: ReviewItem): string {
  const { name, field_id, activity_name } = item.payload;
  const what = typeof field_id === "string" ? field_id : activity_name;
  return typeof name === "string" && typeof what === "string" ? `${name} · ${what}` : item.kind;
}
