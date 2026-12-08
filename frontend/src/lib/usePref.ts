import { useRef, useState } from "react";

/** A boolean the browser remembers (a collapsed panel); without storage it is the default and still works. */
export function usePref(key: string, initial: boolean): [boolean, (v: boolean) => void] {
  const [value, setValue] = useState(() => {
    try {
      const v = localStorage.getItem(key);
      return v === null ? initial : v === "1";
    } catch {
      return initial;
    }
  });
  return [value, (v) => {
    setValue(v);
    try {
      localStorage.setItem(key, v ? "1" : "0");
    } catch {
      // storage blocked: the choice lasts until the page is left
    }
  }];
}

/** A number the browser remembers (a column width), always kept between `min` and `max`; the setter takes the next value from the current one. */
export function useNumberPref(key: string, initial: number, min: number, max: number): [number, (next: (current: number) => number) => void] {
  const clamp = (n: number) => Math.max(min, Math.min(max, n));
  const [value, setValue] = useState(() => {
    try {
      const stored = localStorage.getItem(key);
      return stored !== null && Number.isFinite(Number(stored)) ? clamp(Number(stored)) : initial;
    } catch {
      return initial;
    }
  });
  const latest = useRef(value);
  return [value, (next) => {
    latest.current = clamp(next(latest.current));
    setValue(latest.current);
    try {
      localStorage.setItem(key, String(latest.current));
    } catch {
      // storage blocked: the width lasts until the page is left
    }
  }];
}
