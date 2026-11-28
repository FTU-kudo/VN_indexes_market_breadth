// frontend/components/market-analysis/TechnicalFormula.tsx
// Reusable KaTeX renderer for technical-analysis formulas.
//
// - inline (`displayMode: false`) and display / multiline (`displayMode: true`) variants
// - one module-level cache, so the same TeX is parsed once per page even when it appears in several
//   cards or is re-rendered on every crosshair move
// - never throws: invalid TeX falls back to a readable <code> block with the raw source
// - inherits `currentColor`, so it works in both the light and the dark theme without extra work
// - scrolls horizontally on narrow screens instead of overflowing the card
"use client";
import katex from "katex";
import "katex/dist/katex.min.css";

const CACHE = new Map<string, string>();

function render(tex: string, displayMode: boolean): { html: string; error: boolean } {
  const key = `${displayMode ? "D" : "I"}:${tex}`;
  const cached = CACHE.get(key);
  if (cached !== undefined) return { html: cached, error: false };
  try {
    const html = katex.renderToString(tex, {
      throwOnError: true,
      displayMode,
      strict: false,
      trust: false,
      output: "html",
    });
    CACHE.set(key, html);
    return { html, error: false };
  } catch {
    return { html: "", error: true };
  }
}

/** Exposed for tests: the cache size / a way to verify a formula parses without touching the DOM. */
export function renderTexToHtml(tex: string, displayMode = false): { html: string; error: boolean } {
  return render(tex, displayMode);
}

export default function TechnicalFormula({
  tex,
  display = false,
  label,
  className = "",
}: {
  tex: string;
  display?: boolean;
  /** plain-language description for screen readers */
  label?: string;
  className?: string;
}) {
  const { html, error } = render(tex, display);

  if (error) {
    return (
      <code
        className={`block overflow-x-auto rounded border border-amber-500/30 bg-amber-500/10 px-2 py-1 font-mono text-[11px] text-amber-600 dark:text-amber-400 ${className}`}
        title="This formula could not be rendered; showing the raw expression."
      >
        {tex}
      </code>
    );
  }

  return (
    <span
      role="math"
      aria-label={label ?? tex}
      className={`${display ? "block overflow-x-auto py-0.5 text-[13px] leading-relaxed" : "inline-block align-middle"} ${className}`}
      dangerouslySetInnerHTML={{ __html: html }}
    />
  );
}
