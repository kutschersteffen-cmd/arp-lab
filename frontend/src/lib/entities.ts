const NAMED: Record<string, string> = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: " " };
const ENTITY = /&(?:(amp|lt|gt|quot|apos|nbsp)|#(\d{1,6})|#x([0-9a-f]{1,6}));/gi;

/** Document text as people read it: the HTML entities the parser left in ("Qualification &amp;amp; Referral") become characters, repeated for double-encoded text. Display only; the stored text stays as extracted. */
export function decodeEntities(text: string): string {
  let cur = text;
  for (let i = 0; i < 3 && cur.includes("&"); i++) {
    const next = cur.replace(ENTITY, (m, name?: string, dec?: string, hex?: string) => {
      if (name) return NAMED[name.toLowerCase()];
      const cp = dec ? Number(dec) : parseInt(hex ?? "", 16);
      return cp > 0 && cp <= 0x10ffff ? String.fromCodePoint(cp) : m;
    });
    if (next === cur) break;
    cur = next;
  }
  return cur;
}
