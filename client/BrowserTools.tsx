import { useState, useRef, useEffect } from "react";
import type { Action } from "./webHands";
import { local } from "./browserMode";
import { useJarvis } from "./useJarvis";
import {
  findTarget,
  googleTarget,
  launch,
  openRequest,
  searchTarget,
  type Target,
} from "./openApp";
type Input = { input: React.MutableRefObject<(a: Action) => void> };
export function Slides({ input }: Input) {
  const [page, set] = useState(0),
    [file, load] = useState<File>(),
    [total, count] = useState(3),
    [error, warn] = useState("");
  const screen = useRef<HTMLDivElement>(null),
    canvas = useRef<HTMLCanvasElement>(null);
  const doc = useRef<import("pdfjs-dist").PDFDocumentProxy>();
  useEffect(() => {
    if (!file) return;
    let gone = false,
      task: import("pdfjs-dist").PDFDocumentLoadingTask;
    async function open() {
      const pdf = await import("pdfjs-dist");
      pdf.GlobalWorkerOptions.workerSrc = (
        await import("pdfjs-dist/build/pdf.worker.min.mjs?url")
      ).default;
      const data = await file.arrayBuffer();
      if (gone) return;
      task = pdf.getDocument({ data, isEvalSupported: false });
      const document = await task.promise;
      if (!gone) {
        doc.current = document;
        count(document.numPages);
      }
    }
    open().catch(() => {
      if (!gone)
        warn("Choose an unlocked PDF. Export a PowerPoint deck as PDF first.");
    });
    return () => {
      gone = true;
      doc.current = undefined;
      task?.destroy();
    };
  }, [file]);
  useEffect(() => {
    if (!doc.current || !total) return;
    let gone = false,
      job: import("pdfjs-dist").RenderTask;
    doc.current
      .getPage(page + 1)
      .then((p) => {
        if (gone) return;
        const viewport = p.getViewport({
          scale: Math.min(2, 1800 / p.getViewport({ scale: 1 }).width),
        });
        const c = canvas.current!;
        c.width = viewport.width;
        c.height = viewport.height;
        job = p.render({ canvas: c, viewport });
        return job.promise;
      })
      .catch(() => {
        if (!gone) warn("Unable to display this page.");
      });
    return () => {
      gone = true;
      job?.cancel();
    };
  }, [page, total, file]);
  useEffect(() => {
    let last = 0;
    input.current = (a) => {
      if (performance.now() - last < 450) return;
      if (a === "left" || a === "right") {
        last = performance.now();
        set((i) =>
          Math.max(0, Math.min(total - 1, i + (a === "right" ? 1 : -1))),
        );
      }
      if (a === "pinch" && document.fullscreenElement)
        document.exitFullscreen();
    };
    return () => {
      input.current = () => {};
    };
  }, [total]);
  return (
    <div>
      <label>
        Open PDF slides
        <input
          className="block my-3 w-full"
          type="file"
          accept="application/pdf"
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) {
              set(0);
              load(f);
              count(0);
              warn("");
            }
          }}
        />
      </label>
      <div
        ref={screen}
        className="bg-slate-950 flex flex-col items-center justify-center rounded-xl overflow-hidden"
      >
        {error ? (
          <p>{error}</p>
        ) : file ? (
          <>
            <canvas className="max-h-[80vh] max-w-full" ref={canvas} />
            {!total && "Loading…"}
          </>
        ) : (
          <div className="w-full aspect-video grid place-content-center text-center p-5 bg-gradient-to-br from-indigo-900 to-purple-950">
            <span className="text-teal-200 mb-4">
              GESTUREWAVE / 0{page + 1}
            </span>
            <h2 className="text-3xl font-bold">
              {
                [
                  "Swipe right to advance",
                  "Swipe left to go back",
                  "Open your own PDF above",
                ][page]
              }
            </h2>
          </div>
        )}
        <div className="flex items-center gap-3 p-3">
          <button disabled={!page} onClick={() => set(page - 1)}>
            ←
          </button>
          {total ? page + 1 : 0} / {total}
          <button disabled={page + 1 >= total} onClick={() => set(page + 1)}>
            →
          </button>
          {document.fullscreenEnabled && (
            <button
              onClick={() =>
                document.fullscreenElement
                  ? document.exitFullscreen()
                  : screen.current?.requestFullscreen()
              }
            >
              Fullscreen
            </button>
          )}
        </div>
      </div>
      <p>
        Swipe left or right to navigate. Pinch or press Esc to leave fullscreen.
        Files stay in your browser.
      </p>
    </div>
  );
}

export function Voice({ go }: { go: (s: string) => void }) {
  const [text, write] = useState(""),
    [heard, hear] = useState(""),
    [reply, say] = useState(""),
    [active, set] = useState(false),
    [offer, setOffer] = useState<Target>();
  const jarvis = useJarvis({ hear, say, go, active, set });
  const rec = useRef<any>();
  // The microphone stays on between commands until the user stops it.
  const wanted = useRef(false),
    speaking = useRef(false),
    timer = useRef<number>(),
    failures = useRef(0),
    utterance = useRef<SpeechSynthesisUtterance>();
  const Speech =
    (window as any).SpeechRecognition ||
    (window as any).webkitSpeechRecognition;
  function run(raw: string, spoken = false) {
    const q = raw
      .toLowerCase()
      .trim()
      .replace(/^(?:(?:hey|hello|ok) )?jarvis[, ]*/, "")
      .replace(/[.?!]+$/, "");
    hear(raw);
    write("");
    setOffer(undefined);
    let answer = "Try “open YouTube”, “open Notepad” or “what time is it”.";
    const wantedName = openRequest(q);
    const target = (wantedName && findTarget(wantedName)) || searchTarget(q);
    if (target) {
      const opened = launch(target);
      // The button is the way in when the browser wants a click first.
      if (target.app || !opened) setOffer(target);
      answer = opened
        ? "Opening " + target.name + "."
        : "Your browser blocked the new tab. Use the button below, or allow pop-ups for this site.";
      say(
        target.app
          ? answer +
              " If your browser asks, allow it. Nothing opened? Use the button."
          : answer,
      );
      speak(answer);
      return;
    }
    const path = Object.entries({
      mouse: "virtual-mouse",
      keyboard: "virtual-keyboard",
      presentation: "presentation-mode",
      slides: "presentation-mode",
      game: "gaming-mode",
      gaming: "gaming-mode",
      home: "",
    }).find(([key]) => wantedName?.includes(key));
    if (spoken && /^(stop listening|goodbye|bye|exit)$/.test(q)) {
      stop();
      say("Stopped listening.");
      return;
    }
    if (path) {
      go("/" + path[1]);
      return;
    }
    if (wantedName) {
      answer = "A website can’t open “" + wantedName + "”.";
      setOffer(googleTarget(wantedName));
    } else if (/\btime\b/.test(q))
      answer = new Date().toLocaleTimeString([], {
        hour: "2-digit",
        minute: "2-digit",
      });
    else if (/\b(date|day)\b/.test(q)) answer = new Date().toDateString();
    else if (q.includes("coin"))
      answer = Math.random() < 0.5 ? "Heads" : "Tails";
    else if (q.includes("roll"))
      answer = "You rolled " + (1 + Math.floor(Math.random() * 6));
    else if (!q || q === "hello") answer = "Hello! What would you like to do?";
    else if (spoken) {
      // Probably background talk: show the hint without speaking over it.
      say(answer);
      return;
    }
    say(answer);
    speak(answer);
  }
  function speak(answer: string) {
    // Jarvis would hear the browser talking.
    if (!window.speechSynthesis || (local && active)) return;
    const line = new SpeechSynthesisUtterance(answer);
    speaking.current = true;
    rec.current?.abort(); // do not listen to our own reply
    let finished = false;
    const done = () => {
      if (finished) return;
      finished = true;
      window.clearTimeout(limit);
      if (utterance.current !== line) return; // a newer reply took over
      speaking.current = false;
      start();
    };
    // Some browsers never report the end of speech.
    const limit = window.setTimeout(done, 3000 + answer.length * 100);
    utterance.current = line;
    line.onend = line.onerror = done;
    speechSynthesis.cancel();
    speechSynthesis.speak(line);
  }
  useEffect(
    () => () => {
      wanted.current = false;
      window.clearTimeout(timer.current);
      rec.current?.abort();
      window.speechSynthesis?.cancel();
    },
    [],
  );
  function stop(message?: string) {
    wanted.current = false;
    window.clearTimeout(timer.current);
    rec.current?.abort();
    set(false);
    if (message) say(message);
  }
  function start() {
    if (!wanted.current || speaking.current || rec.current) return;
    const r = new Speech();
    let handled = false;
    rec.current = r;
    r.lang = "en-US";
    r.continuous = true;
    r.interimResults = true;
    const finish = (phrase: string) => {
      window.clearTimeout(timer.current);
      if (handled || !phrase.trim()) return;
      handled = true;
      r.abort(); // the next command starts with a clean transcript
      run(phrase, true);
    };
    r.onresult = (e: any) => {
      if (handled || !wanted.current) return;
      failures.current = 0;
      const results = Array.from(e.results as ArrayLike<any>);
      const phrase = results.map((x) => x[0].transcript).join(" ");
      hear(phrase);
      window.clearTimeout(timer.current);
      if (results.every((x) => x.isFinal)) finish(phrase);
      // Waiting for the final result is slow; act once the words settle.
      else timer.current = window.setTimeout(() => finish(phrase), 600);
    };
    r.onerror = (e: any) => {
      if (e.error === "aborted" || e.error === "no-speech") return;
      if (e.error === "network" && ++failures.current < 3) return;
      stop(
        "Speech unavailable (" +
          e.error +
          "). Check microphone access or type below.",
      );
    };
    // Browsers end recognition after a while; carry on until the user stops.
    r.onend = () => {
      if (rec.current === r) rec.current = undefined;
      if (!handled) window.clearTimeout(timer.current);
      window.setTimeout(start, 150);
    };
    try {
      r.start();
    } catch {
      rec.current = undefined;
      stop("The microphone could not start. Try again.");
    }
  }
  function listen() {
    if (local) {
      window.speechSynthesis?.cancel();
      jarvis.toggle();
      return;
    }
    if (active) {
      stop();
      return;
    }
    window.speechSynthesis?.cancel();
    speaking.current = false;
    failures.current = 0;
    wanted.current = true;
    set(true);
    start();
  }
  return (
    <div className="space-y-5">
      <h2 className="text-xl font-bold">Ask Jarvis</h2>
      <p>
        Tap the microphone once and keep talking.{" "}
        {local
          ? "Speech is recognized on this PC."
          : "Your browser may send audio to its speech service."}{" "}
        Typed commands work without a microphone.
      </p>
      {local || Speech ? (
        <button onClick={listen}>
          {active ? "Listening… Stop" : "Use microphone"}
        </button>
      ) : (
        <p>Speech recognition is unavailable here. Try Chrome or type below.</p>
      )}
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          run(text);
        }}
      >
        <input
          className="min-w-0 flex-1 rounded-xl bg-slate-800 p-3"
          aria-label="Command"
          value={text}
          placeholder="Type a command"
          onChange={(e) => write(e.target.value)}
        />
        <button disabled={!text.trim()}>Run</button>
      </form>
      <div aria-live="polite">
        {heard && <p>You · {heard}</p>}
        <strong className="text-teal-200">{reply}</strong>
        {offer && (
          <button className="block mt-3" onClick={() => launch(offer)}>
            Open {offer.name}
          </button>
        )}
      </div>
      <div className="flex gap-2 flex-wrap">
        {[
          "Open YouTube",
          "Open Notepad",
          "Open Calculator",
          "What time is it?",
          "Today's date",
          "Flip a coin",
          "Roll a die",
          "Open keyboard",
          "Open mouse",
          "Open slides",
          "Open gaming",
        ].map((s) => (
          <button key={s} onClick={() => run(s)}>
            {s}
          </button>
        ))}
      </div>
    </div>
  );
}
