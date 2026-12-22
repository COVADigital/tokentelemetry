/**
 * From Uiverse.io by elijahgummer - https://uiverse.io/elijahgummer/unlucky-rattlesnake-65
 * MIT License, Copyright (c) elijahgummer (Elijah W Gummer)
 *
 * Opens this fork's page on GitHub, where the star is given. No count: a real one would mean asking GitHub each time.
 */
import { Star } from "lucide-react";
import { GithubMark } from "./feedback/BrandIcons";

const REPO_URL = "https://github.com/COVADigital/tokentelemetry";

const CSS = `
.tt-star {
  --face: #121213; --face-60: rgba(18,18,19,.6); --face-0: rgba(18,18,19,0);
  --rainbow: linear-gradient(90deg, hsl(0,100%,63%), hsl(90,100%,63%), hsl(210,100%,63%), hsl(195,100%,63%), hsl(270,100%,63%));
  position: relative; color: #fff; border: 1.28px solid transparent; transition: transform .2s;
  background: linear-gradient(var(--face), var(--face)), linear-gradient(var(--face) 50%, var(--face-60) 80%, var(--face-0)), var(--rainbow);
  background-size: 200%; background-clip: padding-box, border-box, border-box; background-origin: border-box;
  animation: tt-star-rainbow 2s linear infinite;
}
.tt-star::before { content: ""; position: absolute; z-index: 0; bottom: -20%; left: 50%; width: 60%; height: 20%; transform: translateX(-50%); background: var(--rainbow); background-size: 200%; filter: blur(.8rem); animation: tt-star-rainbow 2s linear infinite; }
.tt-star:hover { transform: scale(1.05); }
.tt-star:active { transform: scale(.95); }
[data-theme="light"] .tt-star { --face: #fff; --face-60: rgba(255,255,255,.6); --face-0: rgba(0,0,0,0); color: #121213; }
@keyframes tt-star-rainbow { from { background-position: 0%; } to { background-position: 200%; } }
@media (prefers-reduced-motion: reduce) { .tt-star, .tt-star::before { animation: none; } .tt-star, .tt-star:hover, .tt-star:active { transition: none; transform: none; } }
`;

export function StarButton() {
  return (
    <>
      <style>{CSS}</style>
      <a
        href={REPO_URL}
        title="Opens this fork's page on GitHub, where you can give it a star"
        target="_blank"
        rel="noopener noreferrer"
        className="tt-star group inline-flex h-10 items-center justify-center gap-2 whitespace-nowrap rounded-md px-4 py-2 text-sm font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--tt-brand)] focus-visible:ring-offset-2 focus-visible:ring-offset-[var(--tt-canvas)]"
      >
        <GithubMark size={16} />
        Star on GitHub
        <Star size={16} fill="currentColor" aria-hidden className="text-gray-500 transition-colors duration-200 group-hover:text-yellow-400" />
      </a>
    </>
  );
}
