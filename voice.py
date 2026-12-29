#!/usr/bin/env python3
"""
Enhanced Jarvis Voice Assistant - Alexa-like functionality for Wavy
"""

import webbrowser
import subprocess
import os
import queue
import time
import threading
import ast
import operator
import re
import json
from difflib import get_close_matches
from urllib.parse import quote_plus
import pyautogui
import psutil
from datetime import datetime
import random
import sys
from pathlib import Path

from voice_listen import Listener, Microphone, Recogniser, Speaker

MODEL = Path(__file__).resolve().parent / "models" / "speech-en"

# The speech model also writes "Hey Jarvis" as "Hagervis", "Ajarvis" or "Hage Arvis".
WAKE = re.compile(r"^(?:(?:hey|hay|hage|a|hi|hello|ok|okay)[, ]+)?(?:(?:ha|a)?[jg][ae]rvis|arvis)\b[,.!?: ]*", re.I)


# How long to wait after the last word, in seconds.
COMPLETE, NORMAL, UNFINISHED = .25, .55, 1.3
# Nothing the user could add would change these, so they run almost at once.
QUICK = re.compile(
    r"volume (?:up|down|mute)|mute|(?:play|pause|stop) music|(?:next|previous) song|"
    r"what time is it|(?:what is|what's) the time|what is the date(?: today)?|what's the date|"
    r"battery status|system status|(?:take a )?screenshot|tell me a joke|flip a coin|"
    r"roll (?:a )?dice|stop listening|lock (?:my )?(?:computer|screen)", re.I)
DANGLING = re.compile(
    r"\b(?:the|a|an|and|to|on|in|for|of|with|is|open|launch|start|search|google|look up|"
    r"calculate|plus|minus|times|by|divided|multiplied|volume)$", re.I)
FILLER = re.compile(r"(?:um+|uh+|hmm+|ah+|oh|okay|ok|yeah|yes|no|the|a|and|so|you|i|it)", re.I)
EXIT = re.compile(r"(?:goodbye|good bye|bye|exit|stop(?:ped)? listening|shut down|go(?:ing)? offline|offline)", re.I)
# Short words the speech model tends to get wrong.
MISHEARD = dict.fromkeys(("mud", "moot", "mewed", "muwd", "muse"), "mute")
SITES = ("youtube", "google")
# GestureWave's own pages, opened in the browser tab that started the assistant.
PAGES = {"mouse": "/virtual-mouse", "keyboard": "/virtual-keyboard",
         "presentation": "/presentation-mode", "slides": "/presentation-mode",
         "game": "/gaming-mode", "gaming": "/gaming-mode", "home": "/"}
TOOL = re.compile(r"(?:the )?(?:virtual )?(" + "|".join(PAGES) + r")(?: mode| page)?")

_output = threading.Lock()


def notify(status, **fields):
    # One write per line: the speaking thread reports status too.
    with _output:
        sys.stdout.write("@voice " + json.dumps(dict(status=status, **fields)) + "\n")
        sys.stdout.flush()


def clean(command):
    command = WAKE.sub("", command.lower().strip()).strip(" .,?!")
    command = re.sub(r"^(?:please |can you |could you )+", "", command)
    command = re.sub(r"[, ]+please$", "", command)
    return MISHEARD.get(command, command)


UNITS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen".split())}
TENS = {w: i * 10 for i, w in enumerate(
    "twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}


def digits(text):
    """Turn spoken numbers into digits: 'twenty five plus two' -> '25 plus 2'."""
    out, total, part, active = [], 0, 0, False
    for word in text.lower().replace("-", " ").split() + [""]:
        if word in UNITS or word in TENS:
            part += UNITS.get(word, TENS.get(word, 0))
            active = True
        elif active and word == "hundred":
            part *= 100
        elif active and word == "thousand":
            total, part = total + part * 1000, 0
        else:
            if active:
                out.append(str(total + part))
                total, part, active = 0, 0, False
            out.append(word)
    return re.sub(r"(\d+) point (\d+)", r"\1.\2", " ".join(out)).strip()


def calculate(expression):
    expression = digits(expression)
    for word, symbol in (("multiplied by", "*"), ("divided by", "/"), ("times", "*"),
                         ("plus", "+"), ("minus", "-"), ("x", "*")):
        expression = re.sub(r"\b" + word + r"\b", symbol, expression)
    if len(expression) > 100:
        raise ValueError()
    ops = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
           ast.Div: operator.truediv, ast.Mod: operator.mod}

    def value(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            result = node.value
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            result = -value(node.operand)
        elif isinstance(node, ast.BinOp) and type(node.op) in ops:
            result = ops[type(node.op)](value(node.left), value(node.right))
        else:
            raise ValueError()
        if not abs(result) <= 1e15:
            raise ValueError()
        return result
    return value(ast.parse(expression.strip(), mode="eval").body)


class JarvisVoiceAssistant:
    # Clicking the button is enough. Set GESTUREWAVE_WAKE_WORD=1 to also require
    # "Hey Jarvis" (then follow-ups work without it for 30 seconds).
    wake_required = os.environ.get("GESTUREWAVE_WAKE_WORD") == "1"
    follow_until = 0
    addressed = False
    web = False          # started from the web page
    spoken_at = None     # when the user finished the current command

    def __init__(self):
        self.stopping = threading.Event()
        self.speaker = Speaker(on_done=lambda: self.stopping.is_set() or notify("Listening"))

        # Jarvis greetings and acknowledgments
        self.greetings = [
            "Yes sir?",
            "At your service.", 
            "How may I help?",
            "Hello! Ready to assist."
        ]
        
        self.unknown_ack = [
            "I'm sorry sir, I didn't understand that command. You can say 'help' to see what I can do.",
            "My apologies, sir. I'm not familiar with that command.",
            "I'm afraid I'm not programmed for that, sir."
        ]
        
        # Scan for applications
        self.installed_apps = self._scan_applications()
        
    
    def _scan_applications(self):
        """Scan for installed applications"""
        apps = {
            # Common Windows apps
            'notepad': 'notepad.exe',
            'calculator': 'calc.exe',
            'paint': 'mspaint.exe',
            'explorer': 'explorer.exe',
            'file manager': 'explorer.exe',
            'folder': 'explorer.exe',
            'files': 'explorer.exe',
            'task manager': 'taskmgr.exe',
            'control panel': 'control.exe',
            'command prompt': 'cmd.exe',
            'powershell': 'powershell.exe',
            'snipping tool': 'SnippingTool.exe',
            'magnifier': 'magnify.exe',
            'character map': 'charmap.exe',
            'device manager': 'devmgmt.msc',
            'disk management': 'diskmgmt.msc',
            'event viewer': 'eventvwr.msc',
            'services': 'services.msc',
            'system configuration': 'msconfig.exe',
            'resource monitor': 'resmon.exe',
            'performance monitor': 'perfmon.exe',
            'disk cleanup': 'cleanmgr.exe',
            'defragment': 'dfrgui.exe',
            'settings': 'ms-settings:',
            'photos': 'ms-photos:',
            'gallery': 'ms-photos:',
            'images': 'ms-photos:',
            'calendar': 'outlookcal:',
            'mail': 'outlookmail:',
            'maps': 'bingmaps:',
            'weather': 'bingweather:',
            'news': 'bingnews:',
            'store': 'ms-windows-store:',
            'xbox': 'xbox:',
            'groove music': 'mswindowsmusic:',
            'music': 'mswindowsmusic:',
            'movies tv': 'mswindowsvideo:',
            'videos': 'mswindowsvideo:'
        }
        
        # Add browsers if found
        browser_paths = {
            'chrome': r'C:\Program Files\Google\Chrome\Application\chrome.exe',
            'firefox': r'C:\Program Files\Mozilla Firefox\firefox.exe',
            'edge': r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
        }
        
        for name, path in browser_paths.items():
            if os.path.exists(path):
                apps[name] = path
                apps[f'{name} browser'] = path
                apps['browser'] = path  # Generic browser command
        
        return apps
    
    def speak(self, text, force=False):
        """Reply without waiting: speech plays on its own thread."""
        fields = {"reply": text}
        if self.spoken_at:
            fields["ms"] = round((time.monotonic() - self.spoken_at) * 1000)
            self.spoken_at = None
        notify("Speaking", **fields)
        self.speaker.say(text)

    def open_application(self, app_name):
        """Open an application with detailed feedback"""
        app_name = app_name.lower().strip()
        print(f"[SEARCH] Looking for application: '{app_name}'")
        
        aliases = {"google chrome": "chrome", "microsoft edge": "edge",
                   "note pad": "notepad", "file explorer": "explorer"}
        app_name = re.sub(r"^(?:the|up) ", "", aliases.get(app_name, app_name))
        if app_name not in self.installed_apps and app_name not in SITES:
            close = get_close_matches(app_name, [*self.installed_apps, *SITES], 1, .8)
            app_name = close[0] if close else app_name
        if app_name in SITES:
            return self.open_site(app_name)
        path = self.installed_apps.get(app_name)
        if path:
            try:
                if path.endswith((".msc", ":")):
                    os.startfile(path)
                else:
                    subprocess.Popen([path])
                self.speak(f"Opening {app_name}.")
                return True
            except OSError:
                pass
        self.speak(f"I couldn't open {app_name}. Try Calculator or Notepad.")
        return False

    def open_site(self, name):
        webbrowser.open("https://www." + name + ".com/")
        self.speak(f"Opening {name}.")

    def google_search(self, query):
        """Perform Google search"""
        try:
            print(f"[SEARCH] Searching Google for: {query}")
            search_url = f"https://www.google.com/search?q={quote_plus(query)}"
            webbrowser.open(search_url)
            self.speak(f"Searching for {query}.")
            return True
        except Exception as e:
            print(f"[ERROR] Search error: {e}")
            self.speak(f"Sorry sir, I couldn't search for {query}")
            return False
    
    def process_command(self, command):
        """Process voice command with detailed logging"""
        if not command:
            print("[WARNING] Empty command received")
            return True
        
        print(f"[TARGET] Processing command: '{command}'")
        
        command = clean(command)
        if not command or command in ("hello", "hi", "hey"):
            print("[WAVE] Greeting detected")
            self.speak(random.choice(self.greetings))
        
        elif 'how are you' in command:
            print("[QUESTION] Status question detected")
            responses = [
                "All systems operational, sir. Ready to assist you.",
                "I'm functioning at optimal capacity, sir.",
                "Systems running smoothly, sir. How can I help?",
                "Operating at peak efficiency, sir. What can I do for you?"
            ]
            self.speak(random.choice(responses))
        
        elif 'your name' in command or 'who are you' in command:
            print("[ROBOT] Identity question detected") 
            self.speak("I am Jarvis, your personal AI assistant, sir.")
        
        elif any(word in command for word in ['thank', 'thanks']):
            print("[THANKS] Thank you detected")
            responses = [
                "You're welcome, sir. Always happy to help!",
                "My pleasure, sir.",
                "Happy to assist, sir.",
                "Anytime, sir."
            ]
            self.speak(random.choice(responses))
        
        # Application control
        elif command.startswith(('open ', 'launch ', 'start ')):
            print("[PHONE] Application command detected")
            app_name = command.split(' ', 1)[1].strip()
            print(f"[TARGET] App to open: '{app_name}'")
            tool = TOOL.fullmatch(app_name) if self.web else None
            if tool:
                notify("Opening " + app_name, page=PAGES[tool[1]], at=time.time())
                return True
            self.open_application(app_name)
        elif command.startswith(('search ', 'google ', 'look up ')):
            query = re.sub(r"^(?:search(?: google)?(?: for)?|google|look up) ", "", command)
            self.google_search(query)
        elif command.startswith(('what is ', "what's ", 'who is ', 'when is ', 'where is ', 'how to ')) and not re.fullmatch(
                r"(?:what is|what's) (?:the |my |today's |current )*(?:time|date|battery(?: level| status)?)", command):
            self.google_search(command)

        # System information
        elif re.search(r"\b(?:what|tell|current)\b.*\btime\b|^time$", command):
            print("[TIME] Time request detected")
            current_time = datetime.now().strftime("%I:%M %p")
            response = f"It's {current_time}, sir."
            self.speak(response)
        
        elif re.search(r"\b(?:what|tell|today'?s|current)\b.*\bdate\b|^date$", command):
            print("[DATE] Date request detected")
            current_date = datetime.now().strftime("%A, %B %d, %Y")
            response = f"Today is {current_date}, sir."
            self.speak(response)
        
        elif 'battery' in command:
            print("[BATTERY] Battery status requested")
            self.get_battery_status()
        
        elif 'system status' in command:
            print("[COMPUTER] System status requested")
            self.get_system_status()
        
        # Media control
        elif 'play music' in command:
            print("[MUSIC] Play music command")
            pyautogui.press('playpause')
            self.speak("Playing music, sir.")
        
        elif 'pause music' in command or 'stop music' in command:
            print("[PAUSE] Pause music command")
            pyautogui.press('playpause')
            self.speak("Music paused, sir.")
        
        elif 'next song' in command:
            print("[NEXT] Next song command")
            pyautogui.press('nexttrack')
            self.speak("Next song, sir.")
        
        elif 'previous song' in command:
            print("[PREV] Previous song command")
            pyautogui.press('prevtrack')
            self.speak("Previous song, sir.")
        
        # Volume control
        elif 'volume up' in command:
            print("[VOLUME] Volume up command")
            pyautogui.press('volumeup')
            self.speak("Volume increased, sir.")
        
        elif 'volume down' in command:
            print("[VOLUME] Volume down command")
            pyautogui.press('volumedown')
            self.speak("Volume decreased, sir.")
        
        elif 'volume mute' in command or 'mute' in command:
            print("[MUTE] Mute command")
            pyautogui.press('volumemute')
            self.speak("Volume muted, sir.")
        
        # Computer control
        elif 'screenshot' in command:
            print("[CAMERA] Screenshot command")
            filename = f"screenshot_{int(time.time())}.png"
            pyautogui.screenshot().save(filename)
            self.speak(f"Screenshot saved as {filename}, sir.")
        
        elif command in ("lock computer", "lock screen", "lock my computer", "lock my screen"):
            print("[LOCK] Lock computer command")
            pyautogui.hotkey('win', 'l')
            self.speak("Locking computer, sir.")
        
        # Enhanced commands for more interactivity
        elif 'tell me a joke' in command:
            print("[FUN] Joke requested")
            jokes = [
                "Why don't scientists trust atoms? Because they make up everything!",
                "What did one wall say to the other wall? I'll meet you at the corner!",
                "Why did the scarecrow win an award? Because he was outstanding in his field!",
                "What do you call a fake noodle? An impasta!",
                "How does a penguin build its house? Igloos it together!"
            ]
            joke = random.choice(jokes)
            self.speak(joke)
        
        elif 'flip a coin' in command:
            print("[GAME] Coin flip requested")
            result = random.choice(['heads', 'tails'])
            self.speak(f"It's {result}, sir.")
        
        elif 'roll a dice' in command or 'roll dice' in command:
            print("[GAME] Dice roll requested")
            result = random.randint(1, 6)
            self.speak(f"You rolled a {result}, sir.")
        
        elif 'calculate' in command:
            print("[MATH] Calculation requested")
            try:
                # Extract numbers and operation
                expression = command.replace('calculate', '').strip()
                result = calculate(expression)
                self.speak(f"The result is {result}, sir.")
            except:
                self.speak("Sorry sir, I couldn't calculate that.")
        
        # Help
        elif command in ("help", "help me", "what can you do"):
            print("[QUESTION] Help requested")
            self.show_help()
        
        # Exit commands
        elif EXIT.fullmatch(command):
            print("[WAVE] Exit command detected")
            self.speak("Goodbye sir. Jarvis going offline.")
            return False
        
        else:
            print(f"[QUESTION] Unknown command: '{command}'")
            if self.addressed:
                self.speak(random.choice(self.unknown_ack))
            else:   # probably not meant for Jarvis: show it, but do not talk back
                notify("Not a command I know. Still listening")
        
        return True
    
    def get_battery_status(self):
        """Get battery status"""
        try:
            battery = psutil.sensors_battery()
            if battery:
                percent = battery.percent
                plugged = "charging" if battery.power_plugged else "on battery power"
                response = f"Battery level is {percent}% and {plugged}, sir."
                self.speak(response)
            else:
                self.speak("Battery information is not available on this system, sir.")
        except Exception as e:
            print(f"[ERROR] Battery status error: {e}")
            self.speak("Sorry sir, I couldn't get battery information.")
    
    def get_system_status(self):
        """Get system status"""
        try:
            cpu = psutil.cpu_percent(interval=.2)
            memory = psutil.virtual_memory().percent
            response = f"System status: CPU usage is {cpu}%, Memory usage is {memory}%, sir."
            self.speak(response)
        except Exception as e:
            print(f"[ERROR] System status error: {e}")
            self.speak("Sorry sir, I couldn't get system information.")
    
    def show_help(self):
        """Show help information"""
        help_text = (
            "I am Jarvis, your personal AI assistant. I can open applications, "
            "search Google, control your computer, tell you the time and date, "
            "check system status, and control music. Just say 'Hey Jarvis' followed by your request, sir!"
        )
        self.speak(help_text)
    
    def silence_needed(self, phrase):
        """How long a pause ends this phrase. A command that is already complete
        runs quickly; an unfinished one gets time to continue."""
        command = clean(phrase)
        if not command or DANGLING.search(command):
            return UNFINISHED
        if QUICK.fullmatch(command):
            return COMPLETE
        if command.startswith(("open ", "launch ", "start ")):
            name = command.split(" ", 1)[1]
            path = self.installed_apps.get(name)
            longer = any(other.startswith(name + " ") and target != path
                         for other, target in self.installed_apps.items())
            if name == "youtube" or (path and not longer):
                return COMPLETE
        return NORMAL

    def handle_phrase(self, phrase, spoken_at=None):
        """Run one command. Returns False only when asked to stop listening."""
        phrase = phrase.strip()
        wake = WAKE.match(phrase)
        if not wake:
            if self.wake_required and time.monotonic() >= self.follow_until:
                notify("Listening for Hey Jarvis", heard="")
                return True
            if FILLER.fullmatch(phrase.strip(" .,?!")):
                notify("Listening", heard="")
                return True
        self.addressed, self.spoken_at = bool(wake), spoken_at
        command = phrase[wake.end():] if wake else phrase
        notify("Processing command", heard=phrase, reply="", ms=None)
        try:
            if not command:
                self.speak("Yes?")
            elif not self.process_command(command):
                return False
        except Exception as error:   # one bad command must not end the session
            print(f"[ERROR] Command failed: {error!r}")
            self.speak("Sorry sir, that didn't work.")
        self.follow_until = time.monotonic() + 30
        return True

    def start_assistant(self, recogniser=None):
        """Listen until told to stop. The microphone stays open between commands."""
        with Microphone(on_lost=lambda: notify("Microphone lost. Reconnecting")) as microphone:
            # The microphone is already recording, so words spoken while the
            # speech model loads are not lost.
            listener = Listener(recogniser or Recogniser(MODEL), self.silence_needed, muted=lambda: self.speaker.busy,
                                on_partial=lambda text: notify("Hearing you", heard=text, reply="", ms=None))
            notify("Listening for Hey Jarvis" if self.wake_required else "Listening")
            for phrase, spoken_at in listener.phrases(microphone.blocks(self.stopping)):
                if not self.handle_phrase(phrase, spoken_at):
                    self.speaker.wait()
                    return


# This wrapper class is for integrating with a larger application.
# It is not used by the main() function below but is kept for compatibility.
class VoiceAssistant:
    """Wrapper class for JarvisVoiceAssistant to match expected interface"""
    
    def __init__(self, settings): # Settings class is defined in main()
        self.settings = settings
        self.jarvis = None
        self.listening = False
        
    def start_listening(self):
        """Start the voice assistant"""
        try:
            self.jarvis = JarvisVoiceAssistant()
            self.listening = True
            print("[SUCCESS] Voice assistant started")
        except Exception as e:
            print(f"[ERROR] Failed to start voice assistant: {e}")
    
    def stop_listening(self):
        """Stop the voice assistant"""
        self.listening = False
        print("[STOP] Voice assistant stopped")
    
    def get_status(self):
        """Get voice assistant status"""
        return {
            'active': self.listening,
            'jarvis_available': self.jarvis is not None
        }

def serve():
    """Run under the web server: load everything slow with the microphone off,
    then listen between "start" and "stop" lines on stdin."""
    recogniser = Recogniser(MODEL)
    recogniser.flush()
    recogniser.reset()
    import sounddevice    # noqa: F401 - slow to import, so do it before the click
    assistant = JarvisVoiceAssistant()
    assistant.web = True
    starts = queue.Queue()

    def read_commands():
        # os.read is unbuffered: a blocked sys.stdin would crash the exit.
        while data := os.read(0, 64):
            for line in data.split():
                if line == b"start":
                    assistant.stopping.clear()
                    starts.put(True)
                elif line == b"stop":
                    assistant.stopping.set()
                    assistant.speaker.cancel()
        os._exit(0)    # the web server is gone, so stop listening too

    threading.Thread(target=read_commands, daemon=True).start()
    while starts.get():
        notify("Starting microphone")
        recogniser.reset()
        assistant.follow_until = 0
        assistant.start_assistant(recogniser)
        notify("Voice assistant stopped", off=True)


def main():
    try:
        if "--standby" in sys.argv:
            serve()
        notify("Starting microphone")
        JarvisVoiceAssistant().start_assistant()
    except FileNotFoundError:
        notify("Speech model missing. Run: python download_speech_model.py")
        return 1
    except OSError:
        notify("Microphone unavailable. Check Windows permissions and the input device.")
        return 1
    except Exception as error:
        print(f"{error!r}", file=sys.stderr, flush=True)
        notify("Voice assistant stopped unexpectedly. Restart to try again.")
        return 1
    notify("Voice assistant stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
