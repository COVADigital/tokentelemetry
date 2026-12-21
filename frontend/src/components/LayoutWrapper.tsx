"use client";

import Navigation from "./Navigation";
import FeedbackFloatingButton from "./feedback/FeedbackFloatingButton";
import WhatsNewBanner from "./WhatsNewBanner";
import { NotificationProvider } from "./notifications/NotificationProvider";
import { QuotaProvider } from "./QuotaProvider";
import NotificationToaster from "./notifications/NotificationToaster";
import TokenGate from "./TokenGate";
import TelemetryNotice from "./TelemetryNotice";
import ResearchChannelsCard from "./ResearchChannelsCard";
import LocaleOverlay from "./LocaleOverlay";
import { PrivacyBanner, usePrivacyReveal } from "./Privacy";
import { useEffect, useState } from "react";
import { usePathname } from "next/navigation";

/**
 * Routes rendered without any app chrome.
 *
 * The tray panel is a popover a few hundred pixels wide: a sidebar, banner and
 * ambient canvas have no room there and nowhere to navigate to. It keeps
 * QuotaProvider (its whole content comes from it) and drops the rest, including
 * the notification poller, which would be pure background cost in a panel that
 * never shows a notification.
 */
const BARE_ROUTES = ["/menubar"];

export default function LayoutWrapper({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  usePrivacyReveal();
  const [isCollapsed, setIsCollapsed] = useState(false);

  useEffect(() => {
    // URL override (e.g. ?sidebar=collapsed) wins over localStorage — useful for
    // screenshots and embedded views.
    const params = new URLSearchParams(window.location.search);
    const fromUrl = params.get("sidebar");
    if (fromUrl === "collapsed" || fromUrl === "expanded") {
      // Preserve hydration, then apply the browser-only URL preference.
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setIsCollapsed(fromUrl === "collapsed");
      return;
    }
    const saved = localStorage.getItem("sidebar-collapsed");
    if (saved) setIsCollapsed(saved === "true");
  }, []);

  const toggle = (collapsed: boolean) => {
    setIsCollapsed(collapsed);
    localStorage.setItem("sidebar-collapsed", String(collapsed));
  };

  if (BARE_ROUTES.some((route) => pathname?.startsWith(route))) {
    return (
      <QuotaProvider>
        <body className="min-h-full overflow-hidden bg-[var(--tt-panel)]">{children}</body>
      </QuotaProvider>
    );
  }

  return (
    <NotificationProvider>
      <QuotaProvider>
      <body className="min-h-full flex bg-[var(--tt-canvas)] overflow-hidden">
        <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-[200] focus:rounded-[var(--tt-radius)] focus:bg-[var(--tt-panel)] focus:px-3 focus:py-2 focus:text-[13px] focus:text-[var(--tt-fg)]">Skip to content</a>
        <Navigation isCollapsed={isCollapsed} setIsCollapsed={toggle} />
        <main id="main" tabIndex={-1} className="min-w-0 flex-1 h-screen overflow-y-auto relative outline-none">
          {/* Ambient canvas — single source of background atmosphere */}
          <div aria-hidden className="pointer-events-none absolute inset-0 tt-canvas-glow" />
          <div aria-hidden className="pointer-events-none absolute inset-0 tt-grid opacity-40" />
          {/* Column with a full-height floor, so a page can fill exactly what the
              banner leaves (flex-1 basis-0) instead of h-screen plus the banner.
              Pages center with mx-auto, which turns off stretching: w-full keeps a wide
              table from pushing the whole page past a phone's edge. */}
          <div className="relative z-10 flex min-h-full flex-col *:w-full">
            <PrivacyBanner />
            <WhatsNewBanner />
            <NotificationToaster />
            {children}
          </div>
        </main>
        <FeedbackFloatingButton />
        <TokenGate />
        <TelemetryNotice />
        <ResearchChannelsCard />
        {/* Runtime locale overlay. The language itself is picked in
            Settings → Language; this mount is the only wiring here. */}
        <LocaleOverlay />
      </body>
      </QuotaProvider>
    </NotificationProvider>
  );
}
