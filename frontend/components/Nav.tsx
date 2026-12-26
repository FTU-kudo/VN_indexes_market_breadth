// frontend/components/Nav.tsx
"use client";
import { Activity, BarChart3, BookOpen, CandlestickChart, Database, FileSpreadsheet, History, LayoutDashboard, Menu, Scale, SlidersHorizontal, Sparkles, X } from "lucide-react";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import Clock from "./Clock";
import ThemeToggle from "./ThemeToggle";
import TickerCommandSearch from "./TickerCommandSearch";

type NavItem = {
  href: string;
  label: string;
  /** Shorter label for the bar below 1700px, where nine full labels plus the utilities do not fit. */
  short: string;
  icon: React.ComponentType<{ className?: string }>;
  match: (p: string, fundamental: boolean) => boolean;
  iconCls: string;
  hoverCls: string;
  title?: string;
};

const ITEMS: NavItem[] = [
  { href: "/", label: "Overview", short: "Overview", icon: LayoutDashboard, match: (p) => p === "/", iconCls: "text-blue-600 dark:text-blue-400", hoverCls: "hover:bg-blue-50 hover:text-blue-700 dark:hover:bg-blue-950/50 dark:hover:text-blue-300" },
  { href: "/market-analysis", label: "Market Analysis", short: "Analysis", icon: BarChart3, match: (p) => p.startsWith("/market-analysis"), iconCls: "text-teal-600 dark:text-teal-400", hoverCls: "hover:bg-teal-50 hover:text-teal-700 dark:hover:bg-teal-950/50 dark:hover:text-teal-300", title: "Comprehensive Vietnamese index technical analysis" },
  { href: "/breadth", label: "Market breadth", short: "Breadth", icon: Activity, match: (p) => p.startsWith("/breadth"), iconCls: "text-emerald-600 dark:text-emerald-400", hoverCls: "hover:bg-emerald-50 hover:text-emerald-700 dark:hover:bg-emerald-950/50 dark:hover:text-emerald-300", title: "Advance/decline ratios & market internals" },
  { href: "/valuation", label: "Valuation", short: "Valuation", icon: Scale, match: (p) => p.startsWith("/valuation"), iconCls: "text-violet-600 dark:text-violet-400", hoverCls: "hover:bg-violet-50 hover:text-violet-700 dark:hover:bg-violet-950/50 dark:hover:text-violet-300" },
  { href: "/stock/VIC?view=fundamental", label: "Fundamentals", short: "Fundamentals", icon: FileSpreadsheet, match: (p, f) => p.startsWith("/stock") && f, iconCls: "text-amber-600 dark:text-amber-400", hoverCls: "hover:bg-amber-50 hover:text-amber-700 dark:hover:bg-amber-950/50 dark:hover:text-amber-300" },
  { href: "/screener", label: "Screener", short: "Screener", icon: SlidersHorizontal, match: (p) => p.startsWith("/screener"), iconCls: "text-cyan-600 dark:text-cyan-400", hoverCls: "hover:bg-cyan-50 hover:text-cyan-700 dark:hover:bg-cyan-950/50 dark:hover:text-cyan-300" },
  { href: "/signals", label: "Signals", short: "Signals", icon: Sparkles, match: (p) => p.startsWith("/signals"), iconCls: "text-fuchsia-600 dark:text-fuchsia-400", hoverCls: "hover:bg-fuchsia-50 hover:text-fuchsia-700 dark:hover:bg-fuchsia-950/50 dark:hover:text-fuchsia-300", title: "Opportunity signals, risk warnings and how well they have been validated" },
  { href: "/track-record", label: "Track record", short: "Track record", icon: History, match: (p) => p.startsWith("/track-record"), iconCls: "text-fuchsia-600 dark:text-fuchsia-400", hoverCls: "hover:bg-fuchsia-50 hover:text-fuchsia-700 dark:hover:bg-fuchsia-950/50 dark:hover:text-fuchsia-300", title: "Audit trail of what the Signals tab published: frozen entry prices, index levels and the outcome at 5/20/60/250 sessions" },
  { href: "/method", label: "Method & evidence", short: "Method", icon: BookOpen, match: (p) => p.startsWith("/method"), iconCls: "text-sky-600 dark:text-sky-400", hoverCls: "hover:bg-sky-50 hover:text-sky-700 dark:hover:bg-sky-950/50 dark:hover:text-sky-300", title: "How the signals are built: weights, factors, walk-forward validation and what the published list has earned" },
  { href: "/stock/VIC", label: "Stock analysis", short: "Stock", icon: CandlestickChart, match: (p, f) => p.startsWith("/stock") && !f, iconCls: "text-rose-600 dark:text-rose-400", hoverCls: "hover:bg-rose-50 hover:text-rose-700 dark:hover:bg-rose-950/50 dark:hover:text-rose-300" },
  { href: "/monitor", label: "Data monitor", short: "Monitor", icon: Database, match: (p) => p.startsWith("/monitor"), iconCls: "text-indigo-600 dark:text-indigo-400", hoverCls: "hover:bg-indigo-50 hover:text-indigo-700 dark:hover:bg-indigo-950/50 dark:hover:text-indigo-300", title: "Real-time pipeline & feed health" },
];

function NavInner() {
  const p = usePathname();
  const fundamental = useSearchParams().get("view") === "fundamental";
  const [mobileOpen, setMobileOpen] = useState(false);

  const linkCls = (item: NavItem, active: boolean) =>
    `group inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg px-2 py-1.5 text-[12.5px] font-semibold transition-all duration-150 ${
      active
        ? "bg-gradient-to-r from-blue-600 via-indigo-600 to-cyan-500 text-white shadow-md shadow-indigo-500/30"
        : `text-slate-200 hover:scale-[1.02] ${item.hoverCls}`
    }`;

  return (
    <header className="sticky top-0 z-50 border-b border-slate-800/80 bg-slate-900/95 shadow-sm backdrop-blur-md">
      <div className="flex h-14 w-full flex-nowrap items-center justify-between gap-3 whitespace-nowrap px-4">
        {/* Left: brand + the colour-coded tabs (10; the bar scrolls rather than wraps) */}
        <div className="flex min-w-0 items-center gap-3">
          <Link href="/" className="flex shrink-0 items-center gap-2">
            <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-gradient-to-br from-blue-600 via-indigo-600 to-cyan-500 text-white shadow-md shadow-blue-500/30">
              <svg viewBox="0 0 24 24" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="2.4" aria-hidden>
                <path d="M3 16l4-5 4 3 5-7 5 4" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </span>
            <span className="hidden bg-gradient-to-r from-blue-700 via-blue-500 to-cyan-500 bg-clip-text text-[17px] font-extrabold tracking-tight text-transparent min-[1360px]:inline dark:from-blue-400 dark:via-indigo-400 dark:to-cyan-300">
              VN Market Intelligence
            </span>
          </Link>

          <nav className="hidden min-w-0 items-center gap-0.5 overflow-x-auto xl:flex [scrollbar-width:none]">
            {ITEMS.map((item) => {
              const Icon = item.icon;
              const active = item.match(p, fundamental);
              return (
                <Link key={item.label} href={item.href} title={item.title} className={linkCls(item, active)}>
                  <Icon className={`h-3.5 w-3.5 shrink-0 ${active ? "text-white" : item.iconCls}`} aria-hidden />
                  <span className="min-[1700px]:hidden">{item.short}</span>
                  <span className="hidden min-[1700px]:inline">{item.label}</span>
                </Link>
              );
            })}
          </nav>
        </div>

        {/* Right: Compact Utilities */}
        <div className="flex shrink-0 items-center gap-2">
          <TickerCommandSearch />
          <div className="hidden min-[1500px]:block">
            <Clock />
          </div>
          <span className="hidden h-4 w-px bg-slate-800 sm:block" aria-hidden />
          <ThemeToggle />
          <button
            type="button"
            onClick={() => setMobileOpen((v) => !v)}
            aria-label="Toggle navigation"
            className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-slate-300 hover:bg-slate-950 xl:hidden"
          >
            {mobileOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
          </button>
        </div>
      </div>
      <div className="h-px w-full bg-gradient-to-r from-blue-500/20 via-indigo-500/20 to-cyan-500/20" aria-hidden />

      {/* Mobile / Tablet drawer */}
      {mobileOpen && (
        <nav className="space-y-1 border-t border-slate-800 bg-slate-950 px-4 py-3 xl:hidden">
          {ITEMS.map((item) => {
            const Icon = item.icon;
            const active = item.match(p, fundamental);
            return (
              <Link
                key={item.label}
                href={item.href}
                onClick={() => setMobileOpen(false)}
                className={`flex w-full items-center gap-2 ${linkCls(item, active)}`}
              >
                <Icon className={`h-4 w-4 shrink-0 ${active ? "text-white" : item.iconCls}`} aria-hidden />
                <span>{item.label}</span>
              </Link>
            );
          })}
        </nav>
      )}
    </header>
  );
}

export default function Nav() {
  return <Suspense fallback={<header className="h-14 border-b border-slate-800" />}><NavInner /></Suspense>;
}
