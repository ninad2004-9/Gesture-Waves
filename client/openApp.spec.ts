import { describe, expect, it } from "vitest";
import { findTarget, openRequest, searchTarget } from "./openApp";

const open = (command: string) => {
  const name = openRequest(command);
  return name === undefined ? undefined : findTarget(name)?.url;
};

describe("opening things by voice", () => {
  it.each([
    ["open notepad", "ms-notepad:"],
    ["Open Note Pad.", "ms-notepad:"],
    ["please launch the calculator app", "calculator:"],
    ["can you open my camera please", "microsoft.windows.camera:"],
    ["open Wi-Fi", "ms-settings:network-wifi"],
    ["open youtube", "https://www.youtube.com"],
    ["start Google Chrome", "https://www.google.com"],
    ["open WhatsApp for me", "https://web.whatsapp.com"],
    ["open example dot com", "https://example.com"],
  ])("%s", (command, url) => expect(open(command)).toBe(url));

  it("does not guess", () => {
    expect(open("open the pod bay doors")).toBeUndefined();
    expect(open("open javascript:alert(1)")).toBeUndefined();
    expect(openRequest("i might open notepad later")).toBeUndefined();
    expect(openRequest("what time is it")).toBeUndefined();
  });

  it("searches Google and YouTube", () => {
    expect(searchTarget("search for red pandas & co")?.url).toBe(
      "https://www.google.com/search?q=red%20pandas%20%26%20co",
    );
    expect(searchTarget("play lofi beats on YouTube")?.url).toBe(
      "https://www.youtube.com/results?search_query=lofi%20beats",
    );
    expect(searchTarget("flip a coin")).toBeUndefined();
  });
});
