import { RequestHandler } from "express";
import { ChildProcess } from "child_process";
import { spawnPythonScript } from "../pythonRuntime";
import { createInterface } from "node:readline";

let voiceProcess: ChildProcess | null = null;
const empty = {
  status: "Voice assistant stopped",
  heard: "",
  reply: "",
  ms: null as number | null, // end of speech to action
  page: null as string | null, // GestureWave page Jarvis was asked to open
  at: 0,
};
let state = { ...empty };

// Loading the speech model takes seconds, so a process with the model loaded and
// the microphone off waits while the voice page is open. A click only wakes it.
let standby: Promise<ChildProcess> | null = null;
let standbyTimer: NodeJS.Timeout | undefined;
const STANDBY_IDLE_MS = 150_000; // background tabs may poll only once a minute

function prepare(): Promise<ChildProcess> {
  if (standby) return standby;
  const next = spawnPythonScript("voice.py", ["--standby"], {
    stdio: ["pipe", "pipe", "pipe"],
  });
  standby = next;
  next.then(
    (child) => {
      child.stdin?.on("error", () => {}); // the process may already have ended
      watch(child);
    },
    () => {
      if (standby === next) standby = null;
    },
  );
  return next;
}

function dropStandby() {
  clearTimeout(standbyTimer);
  standby?.then((child) => child.kill()).catch(() => {});
  standby = null;
}

function keepStandby() {
  if (!voiceProcess) prepare().catch(() => {});
  clearTimeout(standbyTimer);
  standbyTimer = setTimeout(dropStandby, STANDBY_IDLE_MS);
  standbyTimer.unref();
}

export const localVoice: RequestHandler = (req, res, next) => {
  const host = req.get("host");
  if (
    !/^(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$/.test(host || "") ||
    !["127.0.0.1", "::1", "::ffff:127.0.0.1"].includes(
      req.socket.remoteAddress,
    ) ||
    (req.get("origin") && req.get("origin") !== req.protocol + "://" + host) ||
    req.get("X-GestureWave") !== "voice"
  ) {
    res.sendStatus(403);
    return;
  }
  next();
};

export const voiceStatus: RequestHandler = (_req, res) => {
  keepStandby();
  res
    .set("Cache-Control", "no-store")
    .json({ ...state, active: !!voiceProcess });
};

/** Switches the microphone off but keeps the process, so the next click is fast. */
async function stopProcess() {
  const child = voiceProcess;
  if (!child) return false;
  await new Promise<void>((resolve) => {
    const done = () => {
      clearTimeout(timer);
      whenOff = undefined;
      resolve();
    };
    // No answer: make sure the microphone really is off.
    const timer = setTimeout(() => {
      child.kill();
      if (voiceProcess === child) voiceProcess = null;
      done();
    }, 1000);
    whenOff = done;
    child.stdin?.write("stop\n");
  });
  state = { ...empty };
  return true;
}

let whenOff: (() => void) | undefined;

function parked(child: ChildProcess) {
  voiceProcess = null;
  state = { ...empty };
  standby ??= Promise.resolve(child);
  whenOff?.();
}

function watch(child: ChildProcess) {
  createInterface({ input: child.stdout! }).on("line", (line) => {
    if (!line.startsWith("@voice ")) return;
    try {
      const event = JSON.parse(line.slice(7));
      if (event.off && voiceProcess === child) parked(child);
      else if (voiceProcess === child) state = { ...state, ...event };
      else failures.set(child, event.status);
    } catch {
      /* Ignore incomplete output during shutdown. */
    }
  });

  child.stderr?.on("data", (data) => {
    console.error(`Python stderr: ${data}`);
  });

  child.on("close", (code) => {
    console.log(`Voice process exited with code ${code}`);
    if (voiceProcess !== child) return;
    voiceProcess = null;
    state = { ...empty, status: code ? failure(state.status) : empty.status };
    whenOff?.();
  });
}

// What a standby process said before it ended, e.g. that the model is missing.
const failures = new WeakMap<ChildProcess, string>();

function failure(status?: string) {
  return !status || status.startsWith("Starting")
    ? "Check Python voice dependencies"
    : status;
}

export const startVoiceControl: RequestHandler = async (_req, res) => {
  try {
    if (voiceProcess) {
      res.status(200).json({ success: true, message: "Already listening" });
      return;
    }

    const child = await prepare();
    standby = null;
    if (child.exitCode !== null || child.signalCode)
      throw new Error(failure(failures.get(child)));
    voiceProcess = child;
    state = { ...empty, status: "Starting microphone" };
    child.stdin?.write("start\n");

    res.status(200).json({
      success: true,
      message: `Voice control started (python pid ${child.pid})`,
    });
  } catch (error) {
    voiceProcess = null;
    const message = error instanceof Error ? error.message : String(error);
    console.error("Error starting voice control:", message);
    res.status(500).json({
      success: false,
      message: "Failed to start voice control: " + message,
    });
  }
};

export const stopVoiceControl: RequestHandler = async (_req, res) => {
  try {
    const wasRunning = await stopProcess();
    res.status(200).json({
      success: true,
      message: wasRunning
        ? "Voice control stopped successfully"
        : "Voice control was not running",
    });
  } catch (error) {
    console.error("Error stopping voice control:", error);
    res.status(500).json({
      success: false,
      message:
        "Failed to stop voice control: " +
        (error instanceof Error ? error.message : String(error)),
    });
  }
};
