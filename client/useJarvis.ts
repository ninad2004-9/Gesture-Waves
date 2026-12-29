import { useEffect, useRef } from "react";
import { local } from "./browserMode";

const headers = { "X-GestureWave": "voice" };

/** Runs the voice panel on the assistant of the local server (voice.py). */
export function useJarvis({
  hear,
  say,
  go,
  active,
  set,
}: {
  hear: (text: string) => void;
  say: (text: string) => void;
  go: (path: string) => void;
  active: boolean;
  set: (active: boolean) => void;
}) {
  const live = useRef(false),
    busy = useRef(false),
    seen = useRef({ heard: "", reply: "", at: 0 });
  const latest = useRef({ hear, say, go });
  latest.current = { hear, say, go };

  function change(on: boolean) {
    live.current = on;
    set(on);
  }
  function post(action: "start" | "stop") {
    return fetch("/api/voice/" + action, {
      method: "POST",
      headers,
      keepalive: action === "stop",
    });
  }

  useEffect(() => {
    if (!local) return;
    let closed = false;
    async function sync() {
      if (busy.current) return;
      try {
        const response = await fetch("/api/voice/status", { headers });
        if (!response.ok) throw new Error();
        const data = await response.json();
        if (closed || busy.current) return;
        const old = seen.current;
        seen.current = data;
        if (data.active !== live.current) {
          change(data.active);
          if (!data.active) {
            latest.current.say(data.status);
            return;
          }
        }
        // Only react to changes, so typed commands keep their answer.
        if (data.heard && data.heard !== old.heard) {
          latest.current.hear(data.heard);
          if (!data.reply) latest.current.say("");
        }
        if (data.reply && data.reply !== old.reply)
          latest.current.say(data.reply);
        if (data.page && data.at !== old.at) latest.current.go(data.page);
      } catch {
        if (!closed && live.current)
          latest.current.say("Connection lost. Check the local server.");
      }
    }
    sync();
    const timer = window.setInterval(sync, active ? 200 : 1000);
    return () => {
      closed = true;
      window.clearInterval(timer);
    };
  }, [active]);

  // Leaving the page also switches the microphone off.
  useEffect(() => {
    const leave = () => {
      if (live.current) post("stop").catch(() => {});
      live.current = false;
    };
    window.addEventListener("pagehide", leave);
    return () => {
      window.removeEventListener("pagehide", leave);
      leave();
    };
  }, []);

  async function toggle() {
    if (busy.current) return;
    busy.current = true;
    const on = !live.current;
    try {
      change(on);
      say("");
      const response = await post(on ? "start" : "stop");
      const data = await response.json();
      if (!data.success) throw new Error(data.message);
      seen.current = { heard: "", reply: "", at: 0 };
    } catch (error) {
      change(false);
      say(error instanceof Error ? error.message : "Jarvis could not start.");
    } finally {
      busy.current = false;
    }
  }
  return { toggle };
}
