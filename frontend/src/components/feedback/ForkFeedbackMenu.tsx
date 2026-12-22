"use client";

// This fork's own feedback menu: everything goes to the fork's issues, with a
// credit line to the original project. Replaces FeedbackMenu in the floating button.
import { Lightbulb, Bug, Sparkles, Mail } from "lucide-react";
import { GithubMark, LinkedinMark } from "./BrandIcons";
import { cn } from "@/lib/cn";

const FORK = "https://github.com/COVADigital/tokentelemetry";
const ORIGINAL = "https://github.com/VasiHemanth/tokentelemetry";

const ITEMS = [
  { icon: Lightbulb, label: "Share an idea", sub: "A feature, a tweak, a wild thought", href: `${FORK}/issues/new?template=feature_request.md` },
  { icon: Bug, label: "Report a bug", sub: "Something acting weird?", href: `${FORK}/issues/new?template=bug_report.md` },
  { icon: Sparkles, label: "Show & tell", sub: "How you're using this version", href: `${FORK}/issues/new?title=${encodeURIComponent("Show & tell: ")}` },
  { icon: Mail, label: "Email support", sub: "support@covadigital.io", href: "mailto:support@covadigital.io" },
  { icon: LinkedinMark, label: "Connect on LinkedIn", sub: "Joseph Bain, who maintains this version", href: "https://www.linkedin.com/in/joseph-g-bain" },
  { icon: GithubMark, label: "More projects", sub: "Other work on GitHub by COVADigital", href: "https://github.com/COVADigital" },
];

type Props = {
  align?: "left" | "right";
  onSelect?: () => void;
};

export default function ForkFeedbackMenu({ align = "left", onSelect }: Props) {
  return (
    <div
      className={cn(
        "w-[280px] rounded-[var(--tt-radius-lg)] border border-[var(--tt-border)] bg-[var(--tt-panel)]/95 backdrop-blur-md shadow-2xl p-2",
        align === "right" && "origin-bottom-right",
      )}
    >
      <div className="px-2.5 pt-1.5 pb-2">
        <div className="text-[11px] font-semibold text-[var(--tt-fg)]">What&apos;s on your mind?</div>
        <div className="text-[10px] text-[var(--tt-fg-dim)] mt-0.5">
          Opens an issue on this version&apos;s GitHub, an email or a profile.
        </div>
      </div>

      <div className="space-y-0.5">
        {ITEMS.map(({ icon: Icon, label, sub, href }) => (
          <a
            key={label}
            href={href}
            target="_blank"
            rel="noopener noreferrer"
            onClick={onSelect}
            className="flex items-start gap-3 rounded-[var(--tt-radius)] px-2.5 py-2 hover:tt-tint-1 transition-colors group"
          >
            <Icon size={14} className="mt-0.5 text-[var(--tt-fg-dim)] group-hover:text-[var(--tt-brand)]" />
            <div className="min-w-0">
              <div className="text-[12px] font-medium text-[var(--tt-fg)]">{label}</div>
              <div className="text-[10.5px] text-[var(--tt-fg-dim)]">{sub}</div>
            </div>
          </a>
        ))}
      </div>

      <a
        href={ORIGINAL}
        target="_blank"
        rel="noopener noreferrer"
        onClick={onSelect}
        className="border-t border-[var(--tt-border)] mt-2 pt-2 pb-1 px-2.5 flex items-center gap-2 text-[10.5px] text-[var(--tt-fg-dim)] hover:text-[var(--tt-fg)]"
      >
        <GithubMark size={12} />
        Based on TokenTelemetry by VasiHemanth
      </a>
    </div>
  );
}
