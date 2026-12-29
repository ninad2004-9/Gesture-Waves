/** Things Jarvis can open from a web page. A page cannot start programs by
 *  itself, but it can open websites, and Windows apps that registered a link. */
export type Target = { name: string; url: string; app: boolean };

const site = (name: string, url: string, ...also: string[]) => ({
  name,
  url: "https://" + url,
  app: false,
  also,
});
const app = (name: string, url: string, ...also: string[]) => ({
  name,
  url,
  app: true,
  also,
});

const targets = [
  app("Notepad", "ms-notepad:", "text editor"),
  app("Calculator", "calculator:", "calc"),
  app("Paint", "ms-paint:", "ms paint", "microsoft paint"),
  app("Settings", "ms-settings:", "windows settings", "control panel"),
  app("Bluetooth settings", "ms-settings:bluetooth", "bluetooth"),
  app(
    "Wi-Fi settings",
    "ms-settings:network-wifi",
    "wifi",
    "wireless settings",
  ),
  app("Sound settings", "ms-settings:sound", "volume settings"),
  app("Display settings", "ms-settings:display", "screen settings"),
  app("Camera", "microsoft.windows.camera:", "webcam"),
  app("Photos", "ms-photos:", "gallery"),
  app("Clock", "ms-clock:", "alarm", "alarms", "timer", "stopwatch"),
  app(
    "Microsoft Store",
    "ms-windows-store:",
    "store",
    "app store",
    "windows store",
  ),
  app("Microsoft Edge", "microsoft-edge:https://www.google.com", "edge"),
  app("Snipping Tool", "ms-screenclip:", "screen snip", "snip"),
  app(
    "Media Player",
    "mswindowsmusic:",
    "music player",
    "windows media player",
  ),
  app("Phone Link", "ms-phone:", "your phone"),
  app("Xbox", "xbox:"),
  app("Windows Security", "windowsdefender:", "defender", "windows defender"),
  app("Visual Studio Code", "vscode:", "vs code", "vscode", "code editor"),
  site("YouTube", "www.youtube.com", "you tube"),
  site("YouTube Music", "music.youtube.com"),
  // Already inside a browser: a new tab is what "open Chrome" can mean here.
  site(
    "Google",
    "www.google.com",
    "google chrome",
    "chrome",
    "browser",
    "new tab",
  ),
  site("Gmail", "mail.google.com", "email", "mail", "g mail"),
  site("Google Maps", "maps.google.com", "maps", "map"),
  site("Google Drive", "drive.google.com", "drive"),
  site("Google Docs", "docs.google.com", "docs"),
  site("Google Sheets", "sheets.google.com", "sheets"),
  site("Google Calendar", "calendar.google.com", "calendar"),
  site("Google Translate", "translate.google.com", "translate", "translator"),
  site("Google Meet", "meet.google.com", "meet"),
  site("Word", "word.cloud.microsoft", "microsoft word", "ms word"),
  site("Excel", "excel.cloud.microsoft", "microsoft excel", "ms excel"),
  site(
    "PowerPoint",
    "powerpoint.cloud.microsoft",
    "microsoft powerpoint",
    "power point",
  ),
  site("Outlook", "outlook.live.com", "microsoft outlook"),
  site("Microsoft Teams", "teams.microsoft.com", "teams"),
  site(
    "WhatsApp",
    "web.whatsapp.com",
    "whats app",
    "what's app",
    "whatsapp web",
  ),
  site("Spotify", "open.spotify.com"),
  site("Instagram", "www.instagram.com", "insta"),
  site("Facebook", "www.facebook.com"),
  site("X", "x.com", "twitter"),
  site("LinkedIn", "www.linkedin.com", "linked in"),
  site("Telegram", "web.telegram.org"),
  site("Discord", "discord.com/app"),
  site("Reddit", "www.reddit.com"),
  site("Pinterest", "www.pinterest.com"),
  site("GitHub", "github.com", "git hub"),
  site("ChatGPT", "chatgpt.com", "chat gpt"),
  site("Claude", "claude.ai"),
  site("Netflix", "www.netflix.com"),
  site("Prime Video", "www.primevideo.com", "amazon prime"),
  site("Amazon", "www.amazon.in"),
  site("Flipkart", "www.flipkart.com"),
  site("Wikipedia", "www.wikipedia.org"),
  site("Stack Overflow", "stackoverflow.com"),
  site("Canva", "www.canva.com"),
  site("Zoom", "app.zoom.us/wc", "zoom meeting"),
];

// Speech writes the same name in several ways: "note pad", "Wi-Fi".
const plain = (text: string) => text.toLowerCase().replace(/[^a-z0-9]/g, "");
const byName = new Map<string, Target>();
for (const { also, ...target } of targets)
  for (const name of [target.name, ...also]) byName.set(plain(name), target);

/** The name after "open", or undefined when nothing should be opened. */
export function openRequest(command: string) {
  return command
    .toLowerCase()
    .trim()
    .replace(/[.?!]+$/, "")
    .match(
      /^(?:(?:can|could) you )?(?:please )?(?:open|launch|start|go to)(?: up)? (.+)$/,
    )?.[1]
    .replace(/^(?:the|my) /, "")
    .replace(/(?: (?:for me|please|now))+$/, "")
    .replace(/ (?:app|application|website|site|page)$/, "")
    .trim();
}

export function findTarget(name: string): Target | undefined {
  const known = byName.get(plain(name));
  if (known) return known;
  const address = name.replace(/\s+dot\s+/g, ".");
  if (/^(?:[a-z0-9-]+\.)+[a-z]{2,}$/.test(address))
    return { name: address, url: "https://" + address, app: false };
}

export function searchTarget(command: string): Target | undefined {
  const q = command.trim().replace(/[.?!]+$/, "");
  const video =
    q.match(/^play (.+?)(?: on you ?tube)?$/i) ??
    q.match(/^search you ?tube for (.+)$/i) ??
    q.match(/^search (?:for )?(.+) on you ?tube$/i);
  if (video)
    return {
      name: "YouTube results for " + video[1],
      url:
        "https://www.youtube.com/results?search_query=" +
        encodeURIComponent(video[1]),
      app: false,
    };
  const query = q.match(/^(?:search|google)(?: google)?(?: for)? (.+)$/i)?.[1];
  if (query) return googleTarget(query);
}

export const googleTarget = (query: string): Target => ({
  name: "Google results for " + query,
  url: "https://www.google.com/search?q=" + encodeURIComponent(query),
  app: false,
});

/** Returns false when the browser blocked the new tab. An app link gives no
 *  answer: the browser asks the user, or ignores it without a recent click. */
export function launch(target: Target) {
  if (target.app) {
    window.location.assign(target.url);
    return true;
  }
  const tab = window.open(target.url, "_blank");
  if (tab) tab.opener = null;
  return !!tab;
}
