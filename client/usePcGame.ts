import { useEffect, useRef, useState } from "react";
import { runner } from "@shared/gaming";

/** Plays a Poki game through the local controller (gaming_controller.py). It
 *  opens the game, shows a floating camera and presses real arrow keys. */
export function usePcGame(level: number, status: (message: string) => void) {
  const [running, run] = useState(false),
    [id, setId] = useState("");
  const session = useRef<AbortController | null>(null),
    revision = useRef(0);
  const stop = () => session.current?.abort();

  useEffect(() => {
    window.addEventListener("pagehide", stop);
    return () => {
      window.removeEventListener("pagehide", stop);
      stop();
    };
  }, []);

  useEffect(() => {
    if (!id) return;
    const timer = window.setTimeout(() => {
      fetch("/api/gaming/session", {
        method: "PATCH",
        headers: { "Content-Type": "application/json", "X-Gaming-Session": id },
        body: JSON.stringify({
          sensitivity: level,
          revision: ++revision.current,
        }),
      }).catch(() => {});
    }, 80);
    return () => window.clearTimeout(timer);
  }, [id, level]);

  async function start(game: string) {
    if (session.current) return;
    const controller = new AbortController();
    session.current = controller;
    revision.current = 0;
    run(true);
    status("Starting camera and opening " + game + "...");
    let ending = "";
    try {
      const response = await fetch("/api/gaming/session", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          practice: false,
          poki: game,
          keys: runner,
          sensitivity: level,
        }),
        signal: controller.signal,
      });
      if (!response.ok) throw new Error((await response.text()).slice(0, 150));
      setId(response.headers.get("X-Gaming-Session") ?? "");
      const stream = response
        .body!.pipeThrough(new TextDecoderStream())
        .getReader();
      let buffer = "";
      while (true) {
        const { value, done } = await stream.read();
        if (done) break;
        const rows = (buffer + value).split("\n");
        buffer = rows.pop()!;
        for (const row of rows) {
          const data = JSON.parse(row);
          if (data.error) throw new Error(data.error);
          status(
            !data.armed
              ? "Keep this tab open. Click Play inside " + game + "."
              : !data.point
                ? "Show one open hand"
                : "Playing " + game,
          );
        }
      }
    } catch (e) {
      if (!controller.signal.aborted)
        ending = e instanceof Error ? e.message : "Controller disconnected.";
    } finally {
      controller.abort();
      session.current = null;
      setId("");
      run(false);
      status(ending);
    }
  }
  return { running, start, stop };
}
