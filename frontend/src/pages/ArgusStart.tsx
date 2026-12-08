import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import { flowHref, settingsHref } from "../lib/argusFlow";
import { errorDetail } from "../lib/barrier";
import type { SchemaRef } from "../types";

/** The Transition plan template, preselected for step 3 by #/argus/new/transition_plan and the Transition Plan hand-over. */
export const PRESETS: Record<string, string> = { transition_plan: "transition_plan_indicators" };

/** Starts a new flow (optionally with a saved universe and a step 3 template) and opens its step 1,
 * replacing the current history entry so Back never lands on the creating route again. */
export async function openNewFlow({ preset, universePath, company, schema, firstScreen }: {
  preset?: string | null;
  universePath?: string;
  company?: NonNullable<Parameters<typeof api.addFlowCompanies>[1]["company"]>;
  schema?: SchemaRef;
  /** `settings` opens the flow's settings screen instead of step 1. */
  firstScreen?: "settings";
} = {}) {
  // A hand-over (universePath) keeps the sending page in history; a redirect replaces the dead route.
  const { flow_id } = await api.createArgusFlow();
  try {
    const presetId = preset ? PRESETS[preset] : undefined;
    const choice = schema ?? (presetId ? await api.installPreset(presetId) : undefined);
    if (choice) {
      await api.patchArgusFlow(flow_id, { schema_choice: {
        kind: "schema", schema_id: choice.schema_id, version: choice.version, profile: null, ...(schema && { pinned: true }),
      } });
    }
    if (universePath) await api.addFlowCompanies(flow_id, { universe_path: universePath });
    if (company) await api.addFlowCompanies(flow_id, { company });
  } catch (err) {
    await api.deleteArgusFlow(flow_id).catch(() => {}); // leave no empty draft behind; the caller shows the first error
    throw err;
  }
  if (universePath || company || schema) window.location.hash = firstScreen ? `#/argus/${flow_id}/${firstScreen}` : flowHref(flow_id, 1);
  else window.location.replace(settingsHref(flow_id));
}

/** #/argus/new[/<preset>]: where old links (Universe, Identify, Documents, Transition Plan) land. */
export function ArgusNew({ preset }: { preset: string | null }) {
  const [error, setError] = useState<string | null>(null);
  const started = useRef(false); // one flow, even when React runs the effect twice
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    openNewFlow({ preset }).catch((err) => setError(errorDetail(err as Error)));
  }, [preset]);
  return (
    <div className="page">
      {error ? (
        <p className="error-text" role="alert">
          Could not start an extraction: {error}. <a href="#/argus">Back to Argus</a>
        </p>
      ) : (
        <p className="muted" role="status">Starting a new extraction…</p>
      )}
    </div>
  );
}
