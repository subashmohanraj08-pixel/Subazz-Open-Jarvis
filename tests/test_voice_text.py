import unittest

from jarvis_pc.voice import tanglish
from jarvis_pc.voice.elevenlabs import detect_language
from jarvis_pc.voice.speaker import clean_for_speech, shorten
from jarvis_pc.voice.wake import parse_wake


class Wake(unittest.TestCase):
    def test_wake_with_command(self):
        for text, command in [("hey jarvis open chrome", "open chrome"), ("Hey Jarvis, volume 40", "volume 40"),
                              ("ok jarvis what time is it", "what time is it"), ("jarvis lock", "lock"),
                              ("hi jar vis mute", "mute"), ("hello Jarvish, battery", "battery"),
                              ("ஜார்விஸ் chrome open pannu", "chrome open pannu")]:
            got = parse_wake(text)
            self.assertTrue(got.woke, text)
            self.assertEqual(got.command, command, text)

    def test_wake_alone(self):
        got = parse_wake("hey jarvis")
        self.assertTrue(got.woke)
        self.assertEqual(got.command, "")

    def test_ordinary_speech_is_ignored(self):
        for text in ["open chrome", "I told jarvis to open chrome", "the jarvisx project", "", None, "hey there"]:
            self.assertFalse(parse_wake(text).woke, text)


class SpeechText(unittest.TestCase):
    def test_clean_for_speech(self):
        self.assertEqual(clean_for_speech("See **this** https://example.com/a?b=1 now"), "See this a link now")

    def test_shorten_cuts_at_a_sentence(self):
        text = "First sentence is here. Second sentence goes on and on and on."
        self.assertEqual(shorten(text, 30), "First sentence is here.")
        self.assertEqual(shorten("short", 30), "short")
        self.assertLessEqual(len(shorten("word " * 100, 40)), 40)

    def test_detect_language_by_script(self):
        self.assertEqual(detect_language("வணக்கம் நண்பா"), "ta")
        self.assertEqual(detect_language("नमस्ते दोस्त"), "hi")
        self.assertIsNone(detect_language("Vanakkam Boss"))


class Tanglish(unittest.TestCase):
    def test_common_tool_results(self):
        cases = {
            "Opened chrome.": "chrome open pannitten.",
            "Volume up.": "Volume ah koottitten.",
            "Volume set to about 40%.": "Volume ah 40 percent ku vachitten.",
            "Muted.": "Mute pannitten.",
            "Locked.": "Screen lock pannitten.",
            "Media: next.": "Adutha paatu pottachu.",
            "Timer #3 set for 10m: Timer.": "10 nimisham ku timer vachitten.",
            "Timer #3 set for 1h 30m: tea.": "1 mani neram 30 nimisham ku timer vachitten.",
            "tea is done": "tea mudinjiduchu, Boss.",
            "Searched youtube for 'lofi music'.": "YouTube la lofi music search pannitten.",
            "Battery: 40% (charging)": "Battery 40 percent, charge aagitu irukku.",
        }
        for english, expected in cases.items():
            self.assertEqual(tanglish.localize(english), expected, english)

    def test_clock_and_greeting(self):
        self.assertEqual(tanglish.localize("Friday, 25 December 2026, 08:10 PM"), "Ippo 08:10 PM. Indru Friday, 25 December 2026.")
        self.assertEqual(tanglish.localize("At your service, Subash. Tell me what to do on this PC."), "Sollunga Subash, naan ready.")

    def test_two_sentences_are_each_translated(self):
        self.assertEqual(tanglish.localize("Opened chrome. Volume up."), "chrome open pannitten. Volume ah koottitten.")

    def test_unknown_text_and_tanglish_pass_through(self):
        for text in ["Chrome open pannitten, Boss.", "The capital of France is Paris."]:
            self.assertEqual(tanglish.localize(text), text)

    def test_english_style_changes_nothing(self):
        self.assertEqual(tanglish.localize("Opened chrome.", "english"), "Opened chrome.")

    def test_denied_and_blocked_are_short_tanglish(self):
        self.assertNotIn("DENIED", tanglish.localize("DENIED: the user declined this action."))
        self.assertNotIn("BLOCKED", tanglish.localize("BLOCKED: /etc is outside the allowed folders"))

    def test_no_tamil_script_in_the_phrasebook(self):
        for text in (tanglish.NEEDS_APPROVAL, tanglish.PRIVATE, tanglish.FAILED, tanglish.DIDNT_UNDERSTAND, tanglish.PROMPT):
            self.assertTrue(all(ord(c) < 0x0b80 or ord(c) > 0x0bff for c in text))


if __name__ == "__main__":
    unittest.main()


class Misheard(unittest.TestCase):
    def test_close_sounding_wake_words_after_a_greeting(self):
        for text, command in [("hey job is volume forty", "volume forty"), ("hey jar this open chrome", "open chrome"),
                              ("hey jarvi lock", "lock"), ("hey jarves lock", "lock"), ("ok java is mute", "mute"),
                              ("hey travis battery", "battery"), ("hey job is", "")]:
            got = parse_wake(text)
            self.assertTrue(got.woke, text)
            self.assertEqual(got.command, command, text)

    def test_ordinary_talk_still_ignored(self):
        for text in ["hey there", "hey guys what's up", "hey service", "hey is anyone home", "hi answer", "hey the tories",
                     "the tories", "job is volume", "hey jobs", "okay harvest", "hello charges lock", "travis is here"]:
            self.assertFalse(parse_wake(text).woke, text)


class SpokenNumbers(unittest.TestCase):
    def test_digits(self):
        from jarvis_pc.voice.numbers import digits
        cases = {"volume forty": "volume 40", "set volume to forty five percent": "set volume to 45 percent",
                 "timer for one hour thirty minutes": "timer for 1 hour 30 minutes", "brightness one hundred": "brightness 100",
                 "open chrome": "open chrome", "twenty one": "21", "set a timer for ten seconds, please": "set a timer for 10 seconds, please",
                 "volume 40": "volume 40", "": ""}
        for spoken, expected in cases.items():
            self.assertEqual(digits(spoken), expected, spoken)
        self.assertEqual(digits(None), "")
