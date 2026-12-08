import type { ReactNode } from "react";
import { WORKSPACES, type WorkspaceId } from "../lib/processes";
import type { Accent } from "../lib/workspaceDrawing";
import { WorkspaceDrawing } from "./WorkspaceDrawing";

/** The head of a workspace's page: breadcrumb, a status pill, its drawing beside the name and purpose, then the buttons (`children`). */
export function WorkspaceHead({ id, pill, accent = null, known = true, children }: { id: WorkspaceId; pill?: ReactNode; accent?: Accent | null; known?: boolean; children?: ReactNode }) {
  const w = WORKSPACES.find((x) => x.id === id)!;
  return (
    <header className="wk-head">
      <p className="wk-head-crumb">
        {w.short ?? w.name} <span>/</span> <span>Overview</span>
      </p>
      {pill && (
        <p className="wk-head-pill">
          <i aria-hidden="true" />
          {pill}
        </p>
      )}
      <div className="wk-head-main">
        <div className="wk-head-drawing">
          <WorkspaceDrawing id={id} accent={accent} known={known} fit />
        </div>
        <div>
          <h1>{w.name}</h1>
          <p className="wk-head-purpose">{w.purpose}</p>
        </div>
      </div>
      {children && <div className="wk-head-actions">{children}</div>}
    </header>
  );
}
