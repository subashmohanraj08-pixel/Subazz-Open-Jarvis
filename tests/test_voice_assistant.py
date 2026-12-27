import threading
import unittest
from unittest import mock

from jarvis_pc.agent import Agent
from jarvis_pc.brain.base import Brain, Decision
from jarvis_pc.brain.offline import OfflineBrain
from jarvis_pc.voice import elevenlabs as E
from jarvis_pc.voice import listener
from jarvis_pc.voice.listener import Assistant
from jarvis_pc.voice.speaker import Spoken

from .common import Base


class FakeSpeaker:
    def __init__(self):
        self.said = []

    def say(self, text):
        self.said.append(text)
        return Spoken("fake", "v", [])


class FakeAgent:
    def __init__(self, reply="Done."):
        self.reply, self.commands = reply, []

    def run(self, text, confirm=None, emit=None):
        self.commands.append(text)
        return self.reply


class Scripted(Brain):
    """Always asks for one tool, then reports the result."""
    label = "scripted"

    def __init__(self, tool, **args):
        self.tool, self.args = tool, args

    def decide(self, ctx, history):
        if history[-1]["role"] == "tool":
            return Decision(say=history[-1]["content"])
        return Decision(tool=self.tool, args=self.args)


class AssistantTests(Base):
    def setUp(self):
        super().setUp()
        self.now = [100.0]
        self.speaker, self.agent = FakeSpeaker(), FakeAgent()
        self.beeps = []
        patcher = mock.patch.object(listener, "beep", lambda: self.beeps.append(1))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.a = Assistant(self.ctx, self.agent, self.speaker, clock=lambda: self.now[0])

    def test_voice_mode_is_switched_on(self):
        self.assertTrue(self.ctx.voice_mode)

    def test_wake_and_command_in_one_sentence(self):
        self.assertEqual(self.a.on_utterance("hey jarvis open chrome"), "open chrome")
        self.assertEqual(self.agent.commands, ["open chrome"])
        self.assertEqual(self.speaker.said, ["Done."])

    def test_other_talk_is_ignored(self):
        self.assertIsNone(self.a.on_utterance("what do you want for dinner"))
        self.assertEqual(self.agent.commands, [])
        self.assertEqual(self.speaker.said, [])

    def test_wake_alone_then_command(self):
        self.assertIsNone(self.a.on_utterance("hey jarvis"))
        self.assertEqual(self.beeps, [1])
        self.now[0] += 3
        self.assertEqual(self.a.on_utterance("volume 40"), "volume 40")
        self.now[0] += 1
        self.assertIsNone(self.a.on_utterance("volume 50"))     # one command per wake

    def test_armed_window_expires(self):
        self.a.on_utterance("hey jarvis")
        self.now[0] += 60
        self.assertIsNone(self.a.on_utterance("volume 40"))
        self.assertEqual(self.agent.commands, [])

    def test_replies_are_spoken_in_tanglish_by_default(self):
        self.agent.reply = "Opened chrome."
        self.a.on_utterance("hey jarvis open chrome")
        self.assertEqual(self.speaker.said, ["chrome open pannitten."])

    def test_english_style(self):
        self.ctx.cfg["reply_style"] = "english"
        self.agent.reply = "Opened chrome."
        self.a.on_utterance("hey jarvis open chrome")
        self.assertEqual(self.speaker.said, ["Opened chrome."])

    def test_a_crash_is_spoken_politely(self):
        self.agent.run = mock.Mock(side_effect=RuntimeError("boom"))
        self.a.on_utterance("hey jarvis open chrome")
        self.assertIn("thappa", self.speaker.said[0])

    def test_finished_timers_are_spoken(self):
        self.ctx.push_event("timer", "tea is done")
        self.a.tick()
        self.assertEqual(self.speaker.said, ["tea mudinjiduchu, Boss."])
        self.a.tick()
        self.assertEqual(len(self.speaker.said), 1)

    # ----- online speech recognition is optional and never required -----
    def online(self, result):
        calls = []

        def stt(audio):
            calls.append(audio)
            if isinstance(result, Exception):
                raise result
            return result
        return Assistant(self.ctx, self.agent, self.speaker, online_stt=stt, clock=lambda: self.now[0]), calls

    def test_online_transcript_replaces_a_misheard_one(self):
        a, calls = self.online("Hey Jarvis, open Spotify")
        self.assertEqual(a.on_utterance("please tell me open spot a fly", b"audio"), None)   # not woken locally -> ignored, never uploaded
        self.assertEqual(calls, [])
        self.assertEqual(a.on_utterance("hey jarvis open spot", b"audio"), "open Spotify")
        self.assertEqual(len(calls), 1)

    def test_online_failure_falls_back_to_the_offline_text(self):
        for err in (E.VoiceError("network", "down"), RuntimeError("x")):
            a, _ = self.online(err)
            self.agent.commands.clear()
            self.assertEqual(a.on_utterance("hey jarvis open chrome", b"audio"), "open chrome")

    def test_online_text_without_the_wake_word_is_not_trusted(self):
        a, _ = self.online("open the pod bay doors")
        self.assertEqual(a.on_utterance("hey jarvis open chrome", b"audio"), "open chrome")

    def test_nothing_is_uploaded_unless_the_wake_word_was_heard(self):
        a, calls = self.online("x")
        a.on_utterance("just chatting about things", b"audio")
        self.assertEqual(calls, [])

    # ----- the loop with a fake microphone -----
    def test_loop_runs_until_stopped_and_flushes_the_mic(self):
        stop = threading.Event()
        chunks = [b"\x00\x00" * 100] * 3

        class Mic:
            flushed = 0

            def read(self, timeout):
                if not chunks:
                    stop.set()
                    return None
                return chunks.pop(0)

            def flush(self):
                Mic.flushed += 1

        class Engine:
            n = 0

            def feed(self, chunk):
                Engine.n += 1
                return ("hey jarvis lock", "") if Engine.n == 2 else (None, "he")

            def reset(self):
                pass

        beats = []
        self.a.run(Mic(), Engine(), stop, heartbeat=lambda: beats.append(1))
        self.assertEqual(self.agent.commands, ["lock"])
        self.assertEqual(Mic.flushed, 1)
        self.assertTrue(beats)


class SafetyByVoice(Base):
    """These use the real Agent and the real safety rules; only the microphone and speakers are fake."""

    def setUp(self):
        super().setUp()
        self.speaker = FakeSpeaker()

    def ask(self, tool, **args):
        agent = Agent(self.ctx, Scripted(tool, **args))
        a = Assistant(self.ctx, agent, self.speaker, clock=lambda: 0.0)
        a.on_utterance("hey jarvis do it")
        return self.speaker.said[-1]

    def test_risky_tools_are_never_approved_by_voice(self):
        victim = self.work / "keep.txt"
        victim.write_text("data")
        said = self.ask("trash_file", path=str(victim))
        self.assertTrue(victim.exists())
        self.assertEqual(said, "Idhu ungaloda approval venum, adhanaala naan pannala. Jarvis screen la kelunga.")

    def test_run_command_is_never_approved_by_voice(self):
        said = self.ask("run_command", command="echo hi")
        self.assertIn("approval", said)

    def test_private_tools_are_not_read_aloud(self):
        self.ctx.cfg["file_roots"] = [str(self.work)]
        for tool, args in (("profile_show", {}), ("whatsapp_chats", {}), ("whatsapp_search", {"query": "x"})):
            said = self.ask(tool, **args)
            self.assertIn("Private", said, tool)

    def test_read_file_is_not_read_aloud(self):
        f = self.work / "secret.txt"
        f.write_text("my secret")
        said = self.ask("read_file", path=str(f))
        self.assertNotIn("secret", said)
        self.assertIn("Private", said)

    def test_safe_tools_still_work(self):
        said = self.ask("calculate", expression="12*(3+4)")
        self.assertIn("84", said)

    def test_offline_brain_end_to_end(self):
        agent = Agent(self.ctx, OfflineBrain())
        a = Assistant(self.ctx, agent, self.speaker, clock=lambda: 0.0)
        a.on_utterance("hey jarvis calculate 2+3")
        self.assertIn("5", self.speaker.said[-1])


if __name__ == "__main__":
    unittest.main()


class ReviewFixes(Base):
    def setUp(self):
        super().setUp()
        self.speaker = FakeSpeaker()

    def ask(self, tool, **args):
        a = Assistant(self.ctx, Agent(self.ctx, Scripted(tool, **args)), self.speaker, clock=lambda: 0.0)
        a.on_utterance("hey jarvis do it")
        return self.speaker.said[-1]

    def test_memory_and_notes_are_not_read_aloud(self):
        from jarvis_pc import tools
        tools.execute(self.ctx, "remember", {"key": "wifi", "value": "HomeNet"})
        tools.execute(self.ctx, "add_note", {"text": "dentist at 5"})
        for tool in ("recall", "list_notes"):
            said = self.ask(tool)
            self.assertNotIn("HomeNet", said)
            self.assertNotIn("dentist", said)
            self.assertIn("Private", said)

    def test_text_that_would_reach_the_ai_prompt_needs_the_screen(self):
        for tool, args in (("remember", {"key": "a", "value": "b"}), ("set_profile", {"field": "name", "value": "x"}),
                           ("clipboard_write", {"text": "x"}), ("add_contact", {"name": "x"})):
            self.assertIn("approval", self.ask(tool, **args), tool)

    def test_only_listed_apps_open_by_voice(self):
        with mock.patch("jarvis_pc.platform_ops.open_app", return_value="Opened x.") as opened:
            self.assertIn("approval", self.ask("open_app", name="logoff"))
            opened.assert_not_called()
            self.ask("open_app", name="chrome")
            opened.assert_called_once()

    def test_prompt_in_voice_mode_has_no_facts_or_contacts(self):
        from jarvis_pc import tools
        from jarvis_pc.brain.base import system_prompt
        tools.execute(self.ctx, "remember", {"key": "wifi", "value": "HomeNet"})
        tools.execute(self.ctx, "add_contact", {"name": "Amma", "note": "mother"})
        self.assertIn("HomeNet", system_prompt(self.ctx))
        self.ctx.voice_mode = True
        text = system_prompt(self.ctx)
        self.assertNotIn("HomeNet", text)
        self.assertNotIn("Amma", text)
        self.assertIn("Tanglish", text)

    def test_loop_survives_an_error_and_does_not_hear_its_own_voice(self):
        a = Assistant(self.ctx, FakeAgent(), self.speaker, clock=lambda: 0.0)
        stop = threading.Event()
        chunks = [b"1" * 10] * 4

        class Mic:
            flushed = 0

            def read(self, timeout):
                if not chunks:
                    stop.set()
                    return None
                return chunks.pop(0)

            def flush(self):
                Mic.flushed += 1

        class Engine:
            n = 0
            resets = 0

            def feed(self, chunk):
                Engine.n += 1
                if Engine.n == 1:
                    raise RuntimeError("engine hiccup")
                return (None, "")

            def reset(self):
                Engine.resets += 1

        self.ctx.push_event("timer", "tea is done")
        with mock.patch.object(threading.Event, "wait", lambda self, t=None: False):
            a.run(Mic(), Engine(), stop)
        self.assertEqual(self.speaker.said, ["tea mudinjiduchu, Boss."])
        self.assertGreaterEqual(Mic.flushed, 1)
        self.assertGreaterEqual(Engine.resets, 1)
        self.assertGreater(Engine.n, 1)            # kept going after the error


class SpokenNumbersReachTheAgent(Base):
    def test_number_words_become_digits(self):
        agent, speaker = FakeAgent(), FakeSpeaker()
        a = Assistant(self.ctx, agent, speaker, clock=lambda: 0.0)
        a.on_utterance("hey job is set volume to forty five")
        self.assertEqual(agent.commands, ["set volume to 45"])
