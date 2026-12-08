import test from "node:test";
import assert from "node:assert/strict";
import { decodeEntities } from "../src/lib/entities.ts";

test("decodeEntities turns parser entities into characters, also when double-encoded", () => {
  assert.equal(decodeEntities("Qualification &amp; Referral department"), "Qualification & Referral department");
  assert.equal(decodeEntities("R&amp;amp;D &amp;amp;amp; more"), "R&D & more");
  assert.equal(decodeEntities("&lt;b&gt; &quot;x&quot; &#39;y&#39; &#x26;"), "<b> \"x\" 'y' &");
});

test("decodeEntities leaves plain text and unknown entities alone", () => {
  assert.equal(decodeEntities("AT&T and a &b; c"), "AT&T and a &b; c");
  assert.equal(decodeEntities("no entity"), "no entity");
  assert.equal(decodeEntities("&#99999999;"), "&#99999999;");
});
