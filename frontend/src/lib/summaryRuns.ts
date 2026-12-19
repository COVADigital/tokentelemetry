// Wording for AI summary attempts and the server that writes them.

import type { SummarizerHealth, SummaryRun } from "./summarizer";

export const seconds = (s: number) => (s < 1 ? "under 1 s" : s < 60 ? `${Math.round(s)} s` : `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`);

/** "took 35 s · 1,200 tokens in, 80 out · model-name", leaving out what wasn't recorded. */
export function runFacts(r: Pick<SummaryRun, "waited_sec" | "duration_sec" | "prompt_tokens" | "completion_tokens" | "reported_model">): string {
  const parts = [];
  if (r.duration_sec !== null) parts.push(`took ${seconds(r.duration_sec)}`);
  if (r.waited_sec !== null && r.waited_sec >= 2) parts.push(`waited ${seconds(r.waited_sec)} first`);
  if (r.prompt_tokens !== null && r.completion_tokens !== null) {
    parts.push(`${r.prompt_tokens.toLocaleString()} tokens in, ${r.completion_tokens.toLocaleString()} out`);
  }
  if (r.reported_model) parts.push(r.reported_model);
  return parts.join(" · ");
}

/** What can honestly be said about the model, never assuming the configured one is loaded. */
export function modelNote(h: Pick<SummarizerHealth, "configured_model" | "offered_models" | "loaded_models">): string {
  const model = h.configured_model;
  if (h.loaded_models) {
    if (h.loaded_models.length === 0) return "The server has no model loaded. It may load one when a summary starts.";
    if (!model) return "No model is chosen in Settings, so the server picks one.";
    return h.loaded_models.includes(model)
      ? "The model chosen in Settings is loaded."
      : "The model chosen in Settings is not loaded. The server may swap it in, or answer with another one.";
  }
  if (!model) return "No model is chosen in Settings, so the server picks one.";
  if (!h.offered_models) return "The server did not list its models.";
  return h.offered_models.includes(model)
    ? "The server lists this model but does not say whether it is loaded."
    : "The server does not list the model chosen in Settings.";
}
