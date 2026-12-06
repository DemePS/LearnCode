/** Static previews shown on the pre-sign-in landing page so a visitor sees what a generated roadmap
 * actually looks like before committing to anything -- not live output (that would cost a real model
 * call per visitor), just three fixed examples in the same shape PageRenderer renders. Picked to match
 * the objectives already named in the app's own copy (the objective-hint text, INTRO_STEPS) and to
 * cover the topics people search for most: Python, web/React, and AI/LLM work. */
export interface ExampleRoadmap {
  objective: string;
  items: { title: string; summary: string }[];
}

export const EXAMPLE_ROADMAPS: ExampleRoadmap[] = [
  {
    objective: "Build a URL shortener in Python",
    items: [
      { title: "Set up the project", summary: "A FastAPI app with a Postgres-backed model for codes and their target URLs." },
      { title: "Generate and resolve short codes", summary: "Turn a long URL into a code, and redirect a code back to its target." },
      { title: "Track clicks", summary: "Record each redirect and show basic counts per link." },
      { title: "Rate-limit and deploy", summary: "Guard the API against abuse, then ship it behind a reverse proxy." },
    ],
  },
  {
    objective: "Learn React by building a Kanban board",
    items: [
      { title: "Scaffold the board", summary: "Columns and cards, rendered from a small in-memory store." },
      { title: "Wire up drag-and-drop", summary: "Move a card between columns and persist its new position." },
      { title: "Persist to local storage", summary: "The board survives a reload without a backend yet." },
      { title: "Sync in real time", summary: "A small WebSocket server pushes every change to other open tabs." },
    ],
  },
  {
    objective: "Build an AI agent that can browse the web",
    items: [
      { title: "Wire up the model client", summary: "Call an LLM API and stream its replies to the terminal." },
      { title: "Give it a search tool", summary: "Let it call a web-search function and read back the results." },
      { title: "Add memory", summary: "Keep the conversation across turns so it can refer back to earlier answers." },
      { title: "Guard against bad tool calls", summary: "Validate what the model asks for before actually running it." },
    ],
  },
];
