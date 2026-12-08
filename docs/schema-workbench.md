# Schema Workbench

The Schema Workbench edits the field definitions that R&D Lab and Argus use. For a ratified taxonomy, ARP generates the starting fields per activity. Analysts review and edit them in the taxonomy library; Argus uses the same field editor for its own extraction schemas.

## Defining a field

| Setting | Purpose |
|---|---|
| Meaning, data type, unit | What value is meant and how it is shown. |
| Extraction instructions, search terms | What counts as evidence, and the wording that points to the field in reports. |
| Document types, sections, fallback | Where Argus looks first, and whether it may widen the search when a preferred source is missing. |
| Checks and evidence | Values and quotes pass the existing type, plausibility and source checks. |

## From draft to run

1. In the taxonomy library open the ratified version, open **Schema Workbench**, edit a field and save it as a new draft version. A save made from an older version is refused with a conflict message.
2. **Try in Argus** opens an extraction with that exact schema version for a test on one company. An approver can then release the version; the released version stays available in Theme Builder while the next one is edited.
3. A theme run stores the exact schema version it started with. With the funnel on, the funnel takes its search terms and field names from that version's activity fields; with the funnel off, evidence search keeps the activity's seed keywords.
4. Save companies from the results as a universe and send them to Argus with **Argus →**. Argus starts with the schema version of the source run.
5. The run stores the exact schema version it used.
