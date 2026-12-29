import unittest
from unittest.mock import Mock, patch
import numpy as np
from voice import COMPLETE, NORMAL, UNFINISHED, JarvisVoiceAssistant, calculate
from voice_listen import BLOCK, RATE, Listener


class FakeRecogniser:
    """'Recognises' one scripted phrase per burst of loud audio."""
    def __init__(self, *phrases):
        self.phrases, self.text = list(phrases), ""
    def reset(self):
        self.text = ""
    def feed(self, samples):
        if samples.any() and not self.text:
            self.text = self.phrases.pop(0)
        return self.text
    def flush(self):
        return self.text


def audio(*parts):
    """(loud, seconds) parts -> timestamped blocks."""
    t = 0
    for loud, seconds in parts:
        for _ in range(round(seconds * RATE / BLOCK)):
            t += BLOCK / RATE
            yield t, np.full(BLOCK, .2 if loud else 0, np.float32)


class VoiceTests(unittest.TestCase):
    def setUp(self):
        self.jarvis = JarvisVoiceAssistant.__new__(JarvisVoiceAssistant)
        self.jarvis.installed_apps = {"notepad": "notepad.exe", "calculator": "calc.exe"}
        self.jarvis.speak = Mock()
        self.jarvis.open_application = Mock()
        self.jarvis.google_search = Mock()
        mute = patch("builtins.print")
        mute.start()
        self.addCleanup(mute.stop)
        self.notify = patch("voice.notify").start()
        self.addCleanup(patch.stopall)

    def test_combined_wake(self):
        self.jarvis.handle_phrase("Hey Jarvis, please open Calculator.")
        self.jarvis.open_application.assert_called_once_with("calculator")
        self.jarvis.speak.assert_not_called()

    def test_misheard_wake_word(self):
        for wake in ("Hagervis", "Hay Jarvis", "Hage Arvis", "Ajarvis", "A Jarvis,"):
            self.jarvis.handle_phrase(wake + " open calculator")
        self.assertEqual(self.jarvis.open_application.call_count, 5)

    def test_background(self):
        self.jarvis.handle_phrase("they said Jarvis open calculator")
        self.jarvis.open_application.assert_not_called()

    def test_open_tool_page(self):
        self.jarvis.web = True
        self.jarvis.handle_phrase("Open virtual keyboard")
        self.assertEqual(self.notify.call_args.kwargs["page"], "/virtual-keyboard")
        self.jarvis.handle_phrase("Open Notepad")
        self.jarvis.open_application.assert_called_once_with("notepad")

    def test_time_is_local(self):
        self.jarvis.handle_phrase("Okay Jarvis, what is the time?")
        self.jarvis.google_search.assert_not_called()
        self.jarvis.speak.assert_called_once()

    def test_search(self):
        self.jarvis.handle_phrase("Jarvis search for history of chips")
        self.jarvis.google_search.assert_called_once_with("history of chips")

    def test_no_wake_word_needed_ever(self):
        with patch("voice.time.monotonic", return_value=100) as clock:
            self.jarvis.handle_phrase("Open Notepad")
            clock.return_value = 5000
            self.jarvis.handle_phrase("Open Calculator")
        self.assertEqual(self.jarvis.open_application.call_count, 2)

    def test_small_talk_is_ignored(self):
        for phrase in ("we had a good time yesterday", "I will help him update it", "he said bye to them", "okay"):
            self.assertTrue(self.jarvis.handle_phrase(phrase))
        self.jarvis.speak.assert_not_called()

    def test_failing_command_keeps_session(self):
        self.jarvis.open_application.side_effect = RuntimeError()
        self.assertTrue(self.jarvis.handle_phrase("open notepad"))

    def test_pause_depends_on_phrase(self):
        for phrase, pause in (("Open Notepad", COMPLETE), ("Hey Jarvis, what time is it?", COMPLETE),
                              ("Search for cats", NORMAL), ("Open", UNFINISHED), ("Hey Jarvis", UNFINISHED)):
            self.assertEqual(self.jarvis.silence_needed(phrase), pause, phrase)

    def test_one_stream_many_phrases(self):
        listener = Listener(FakeRecogniser("open notepad", "open calculator"), self.jarvis.silence_needed)
        heard = list(listener.phrases(audio((0, 1), (1, 1), (0, 2), (1, 1), (0, 2))))
        self.assertEqual([text for text, _ in heard], ["open notepad", "open calculator"])
        self.assertAlmostEqual(heard[0][1], 2, delta=.1)

    def test_own_voice_is_ignored(self):
        listener = Listener(FakeRecogniser("open notepad"), self.jarvis.silence_needed, muted=lambda: True)
        self.assertEqual(list(listener.phrases(audio((1, 1), (0, 2)))), [])

    def test_follow_up(self):
        self.jarvis.wake_required = True
        with patch("voice.time.monotonic",return_value=100) as clock:
            self.jarvis.handle_phrase("Hello Jarvis")
            clock.return_value = 125
            self.jarvis.handle_phrase("open notepad")
            clock.return_value = 150
            self.jarvis.handle_phrase("open calculator")
            clock.return_value = 181
            self.jarvis.handle_phrase("open paint")
        self.assertEqual(self.jarvis.open_application.call_count,2)

    def test_stop(self):
        self.assertFalse(self.jarvis.handle_phrase("Jarvis stop listening"))

    def test_math(self):
        self.assertEqual(calculate("12 plus 4 times 3"),24)
        with self.assertRaises(ValueError):
            calculate("print(123)")
        self.assertEqual(calculate("twenty five divided by five"), 5)
        self.assertEqual(calculate("two hundred plus one"), 201)


if __name__ == "__main__":
    unittest.main()
