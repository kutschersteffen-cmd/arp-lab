import type { WorkspaceId } from "../lib/processes";
import { WORKSPACE_ICONS } from "../lib/workspaceIcons";

const KEY = { argus: "argus", rdLab: "rdlab", stewardiq: "stewardiq", transitionIntel: "transition", dataHub: "datahub" } as const;

/** A workspace's 16 px icon. Its highlighted piece is amber while the workspace has open review items, else a faint copy of the outline. */
export function WorkspaceIcon({ id, hot }: { id: WorkspaceId; hot: boolean }) {
  const paths = WORKSPACE_ICONS[KEY[id]];
  const fill = hot ? "var(--arp-amberDot)" : "currentColor";
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={paths.outline} />
      <path data-hot d={paths.hot} fill={fill} stroke={fill} strokeWidth="1.6" opacity={hot ? undefined : 0.35} />
    </svg>
  );
}
