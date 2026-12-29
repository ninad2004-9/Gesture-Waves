// The interface of the live site. `npm run dev:desktop` shows the older pages
// that drive the whole PC through Python.
export const hosted = import.meta.env.MODE !== "desktop";

// The local server is there, so Jarvis on this PC can handle speech.
export const local = import.meta.env.MODE !== "hosted";

export function openControls() {
  document.getElementById("controls")?.scrollIntoView({ block: "start" });
}
