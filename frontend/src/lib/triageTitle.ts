const words = (t: string) => t.toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();

/** The title without its leading "<category>:", which the chip beside it already says ("VOICE L3 validation: ..." under "VOICE L3+ validation"). */
export function titleWithoutCategory(title: string, categoryLabel: string): string {
  const cut = title.indexOf(": ");
  if (cut <= 0) return title;
  const prefix = words(title.slice(0, cut));
  const label = words(categoryLabel);
  const rest = title.slice(cut + 2).trim();
  return rest && prefix && (label.includes(prefix) || prefix.includes(label)) ? rest : title;
}
