import type { ReactNode } from "react";

/** The head of an Argus screen: a 48 px breadcrumb row (screen / what it shows) with its buttons on the right. */
export function ScreenHead({ screen, crumbs, children }: { screen: string; crumbs: ReactNode; children?: ReactNode }) {
  return (
    <header className="scr-head">
      <h1 className="scr-crumb">
        {screen} <span className="scr-sep">/</span> {crumbs}
      </h1>
      {children && <div className="scr-actions">{children}</div>}
    </header>
  );
}
