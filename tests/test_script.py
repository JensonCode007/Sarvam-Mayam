import json
from unittest import TestCase
from unittest.mock import Mock, patch

from backend import agent, render, visuals
from backend.evidence import Evidence

PAGES = [{"page": 1, "text": "Ana ana@example.com\nAbstract\nEarlier work is slow. We propose a model based solely on atten-\ntion mechanisms. It is fast."},
         {"page": 2, "text": "The big model reaches 28.4 BLEU while ConvS2S reaches 25.16 BLEU on the English-\nto-German task."}]


def scene(kind="quote", items=(), quote="", unit=""):
    return dict(title="Title", text="Spoken text.", quote=quote, visual=dict(kind=kind, items=list(items), unit=unit))


def line_scene(kind="quote", items=(), quote="We propose a model based solely on attention mechanisms", **more):
    """A scene the way the model returns it, with items as plain lines."""
    return dict(dict(title="Attention replaces recurrence", text="Spoken text.", quote=quote,
                     visual=dict(kind=kind, items=list(items), main="", unit="")), **more)


def item(label, value=None, group=""):
    return dict(label=label, value=value, group=group, focus=False)


def reply(content):
    return {"choices": [{"message": {"content": content}}]}


class EvidenceTests(TestCase):
    def setUp(self):
        self.evidence = Evidence(PAGES)

    def test_quote_is_found_across_line_breaks(self):
        found = self.evidence.locate("we propose a model based solely on attention mechanisms")
        self.assertEqual(found["page"], 1)
        self.assertEqual(found["quote"], "We propose a model based solely on attention mechanisms.")
        self.assertEqual(found["before"], "Earlier work is slow.")
        self.assertEqual(found["after"], "It is fast.")

    def test_compound_words_keep_their_hyphen(self):
        found = self.evidence.locate("25.16 BLEU on the English-to-German task")
        self.assertIn("English-to-German task.", found["quote"])

    def test_invented_and_short_quotes_are_not_cited(self):
        self.assertIsNone(self.evidence.locate("The model also won a cooking competition last year"))
        self.assertIsNone(self.evidence.locate("It is fast"))

    def test_bars_need_numbers_from_the_paper(self):
        good = agent.check(scene("bars", [item("Big", 28.4), item("ConvS2S", 25.16)], unit="BLEU"), self.evidence)
        self.assertEqual(good["visual"]["kind"], "bars")
        quote = "The big model reaches 28.4 BLEU"
        invented = [item("Big", 99.9), item("ConvS2S", 25.16)]
        cited = agent.check(scene("bars", invented, quote), self.evidence)
        self.assertEqual((cited["visual"]["kind"], cited["source"]["page"]), ("quote", 2))
        plain = agent.check(scene("bars", invented), self.evidence)
        self.assertEqual((plain["visual"]["items"], plain["source"]), ([], None))

    def test_labels_with_unknown_numbers_are_dropped(self):
        made = agent.check(scene("steps", [item("Train on 4500 machines"), item("Read all words"), item("Reach 28.4")]), self.evidence)
        self.assertEqual([i["label"] for i in made["visual"]["items"]], ["Read all words", "Reach 28.4"])
        told = dict(title="Words are read at once", text="It is fast.", quote="The big model reaches 28.4 BLEU while",
                    visual=dict(kind="points", items=[item("Costs 97 dollars")]))
        self.assertIn("97", " ".join(agent.doubts([told], self.evidence)))

    def test_unusable_visuals_do_not_fail_the_video(self):
        for visual in [{}, {"kind": "hologram"}, {"kind": "steps", "items": "no"}, {"kind": "compare", "items": []}]:
            self.assertEqual(agent.check(dict(scene(), visual=visual), self.evidence)["visual"]["items"], [])


class ProviderTests(TestCase):
    def test_reference_list_is_not_sent(self):
        text = "Introduction\n" + "Useful sentence. " * 50 + "\nReferences\n[1] Someone"
        self.assertNotIn("Someone", agent.excerpt(text))
        self.assertLess(len(agent.excerpt("a" * 500_000)), 161_000)

    def script(self, *replies):
        with patch("backend.agent.sarvam", side_effect=[reply(r) for r in replies]) as sarvam:
            try:
                return agent.write("Paper", "", Evidence(PAGES)), sarvam.call_args_list
            except agent.VideoError:
                return None, sarvam.call_args_list

    def test_cut_off_script_is_asked_for_again(self):
        good = json.dumps({"scenes": [line_scene()] * 4})
        with self.assertLogs(level="WARNING"):
            scenes, calls = self.script('{"scenes": [', good)
        self.assertEqual((len(scenes), len(calls)), (4, 2))
        self.assertEqual(len(calls[1].kwargs["messages"]), 2)
        with self.assertLogs(level="WARNING"):
            self.assertEqual(self.script(None, "", "{}")[0], None)

    def test_model_is_told_what_the_paper_does_not_support(self):
        bad = line_scene(title="The Results", text="It is 97 percent better.", quote="We made this sentence up for the video")
        scenes, calls = self.script(json.dumps({"scenes": [line_scene()] * 3 + [bad]}),
                                    json.dumps({"scenes": [line_scene()] * 4}))
        asked = calls[1].kwargs["messages"][-1]["content"]
        for words in ("scene 4: the title", "scene 4: the quote", "does not contain 97"):
            self.assertIn(words, asked)
        self.assertEqual(scenes[3]["title"], "Attention replaces recurrence")

    def test_titles_must_say_something(self):
        for title, plain in [("The Problem", 1), ("Key Results", 1), ("How the idea works step two", 1),
                             ("Results improve with depth", 0), ("Adapters slow every answer", 0)]:
            self.assertEqual(len(list(agent.doubts([line_scene(title=title)], Evidence(PAGES)))), plain, title)

    def test_better_of_two_drafts_is_used(self):
        one = json.dumps({"scenes": [line_scene()] * 3 + [line_scene(title="Results")]})
        two = json.dumps({"scenes": [line_scene(title="Method")] * 4})
        scenes, calls = self.script(one, two)
        self.assertEqual((scenes[0]["title"], len(calls)), ("Attention replaces recurrence", 2))

    def test_lines_become_items(self):
        made = agent.picture(dict(kind="bars", items=["Big = 1,028.4", "Small = 2.3 x 10^19", "None"], main="Big = 1,028.4", unit=""))
        self.assertEqual([(i["label"], i["value"], i["focus"]) for i in made["items"]],
                         [("Big", 1028.4, True), ("Small", None, False), ("None", None, False)])
        made = agent.picture(dict(kind="compare", items=["Old: one word at a time", "New: all words"]))
        self.assertEqual([(i["group"], i["label"]) for i in made["items"]], [("Old", "one word at a time"), ("New", "all words")])

    @patch("backend.agent.time.sleep")
    @patch("backend.agent.requests.post")
    def test_rate_limits_are_retried(self, post, sleep):
        ok = Mock(status_code=200, json=Mock(return_value={"ok": True}))
        post.side_effect = [Mock(status_code=429), Mock(status_code=503), ok]
        self.assertEqual(agent.post("https://example.com", {}), {"ok": True})
        for status, words in [(403, "API key"), (402, "credits"), (429, "rate limit")]:
            post.side_effect = None
            post.return_value = Mock(status_code=status, text="reason")
            with self.assertRaisesRegex(agent.VideoError, words):
                agent.post("https://example.com", {})

    @patch("backend.agent.sarvam", return_value={"translated_text": "नमस्ते"})
    def test_translation_covers_labels_and_keeps_evidence(self, sarvam):
        source = dict(page=1, before="", quote="English", after="")
        original = dict(title="A", text="B", source=source,
                        visual=dict(kind="compare", unit="", items=[item("C", group="G"), item("28.4", group="G")]))
        result = agent.translate(original, "hi-IN")
        self.assertEqual(result["visual"]["items"][0]["label"], "नमस्ते")
        self.assertEqual(result["visual"]["items"][1]["label"], "28.4")
        self.assertEqual(result["source"], source)
        self.assertEqual(sarvam.call_count, 4)

    def test_every_language_has_a_voice(self):
        self.assertEqual(set(agent.VOICES), set(agent.LANGUAGES))


class PageTests(TestCase):
    def test_captions_cover_the_narration(self):
        text = "Every word becomes a vector, and attention compares all of the words at once before the decoder runs. Done."
        lines = visuals.cues(text, 2, 10)
        self.assertEqual(" ".join(c["text"] for c in lines), text)
        self.assertEqual((lines[0]["start"], lines[-1]["end"]), (2, 12))
        self.assertTrue(all(len(c["text"]) <= visuals.LINE for c in lines))
        self.assertTrue(all(a["end"] == b["start"] for a, b in zip(lines, lines[1:])))

    def test_paper_and_model_text_is_escaped(self):
        bad = "<script>alert(1)</script>"
        source = dict(page=1, before=bad, quote=bad, after=bad)
        for kind in ("steps", "bars", "compare", "points", "quote"):
            items = [dict(label=bad, value=n, group=bad + str(n), focus=False) for n in (1, 2)]
            one = dict(title=bad, text=bad, source=source, start=0, duration=5, cues=visuals.cues(bad, 0, 4),
                       visual=dict(kind=kind, items=items, unit=bad))
            html = render.page([one], "en-IN", bad, 5)
            self.assertEqual(html.count("<script>"), 1, kind)
