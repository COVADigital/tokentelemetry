/** Runs before the first paint. Kept apart from privacy.ts, which is browser-only. */
export const PRIVACY_INIT_SCRIPT = `try{if(localStorage.getItem("tt-privacy")==="on")document.documentElement.setAttribute("data-privacy","starting")}catch(e){}`;
