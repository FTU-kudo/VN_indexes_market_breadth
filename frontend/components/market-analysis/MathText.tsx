"use client";
import katex from "katex";
import "katex/dist/katex.min.css";
import { useMemo } from "react";

export default function MathText({ tex, className = "" }: { tex: string; className?: string }) {
  const html = useMemo(() => {
    try {
      return katex.renderToString(tex, { throwOnError: false, displayMode: false });
    } catch {
      return tex;
    }
  }, [tex]);

  return <span className={className} dangerouslySetInnerHTML={{ __html: html }} />;
}
