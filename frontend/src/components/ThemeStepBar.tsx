import "./themeBuilder.css";
import { currentStep, THEME_STEPS, type StepState } from "../lib/themeSteps";

/** The five steps of a theme: finished ones are ticked, the one waiting on a person (or next) is `aria-current`. */
export function ThemeStepBar({ states }: { states: StepState[] }) {
  const current = currentStep(states);
  return (
    <nav className="theme-steps" aria-label="Theme Builder steps">
      <ol>
        {THEME_STEPS.map((name, i) => (
          <li key={name} data-state={states[i] ?? "open"} aria-current={i === current ? "step" : undefined}>
            {name}
          </li>
        ))}
      </ol>
    </nav>
  );
}
