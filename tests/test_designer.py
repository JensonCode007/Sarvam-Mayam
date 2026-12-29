import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Box
from unittest import TestCase
from unittest.mock import MagicMock, patch

from sarvam_managed_agents import NotFoundError

from backend import designer, render, visuals

PAGE = "<html><head><title>9999</title><style>p{width:777px}</style></head><body><p>{}</p><script>x=555</script></body></html>"


def scene(**more):
    return dict(dict(title="Smaller", text="It shrinks.", start=10.0, duration=4.0, source=None,
                     cues=[dict(start=10.25, end=13.5, text="It shrinks.")],
                     visual=dict(kind="bars", unit="GB", items=[
                         dict(label="Before", value=350.0, group="", focus=False),
                         dict(label="After", value=1.5, group="", focus=True)])), **more)


class BriefTests(TestCase):
    def test_times_count_from_the_start_of_the_scene(self):
        text = designer.brief(scene(), "Tamil", "Paper")
        self.assertIn("exactly 4.0 seconds", text)
        self.assertIn("0.25  It shrinks.", text)
        self.assertIn("Before: 350 GB", text)
        self.assertIn("After: 1.5 GB [accent colour]", text)
        self.assertIn("in Tamil", text)
        self.assertNotIn("chart", text)

    def test_no_chart_without_values(self):
        plain = scene(visual=dict(kind="quote", unit="", items=[]))
        self.assertIn("don't draw anything that looks like a chart", designer.brief(plain, "English", "Paper"))


class ProblemTests(TestCase):
    def check(self, words="350 GB", size=(1080, 900), duration="4.0", code=0):
        info = json.dumps({"streams": [dict(width=size[0], height=size[1])], "format": {"duration": duration}})
        with patch.object(designer.subprocess, "run", return_value=Box(returncode=code, stdout=info)):
            return designer.problem(Path("x"), PAGE.replace("{}", words), designer.brief(scene(), "English", "P"), 4.0)

    def test_good_clip(self):
        self.assertIsNone(self.check())
        self.assertIsNone(self.check("2 parts"))

    def test_bad_clips(self):
        self.assertIn("not in the script", self.check("97% better"))
        self.assertIn("size", self.check(size=(720, 1280)))
        self.assertIn("length", self.check(duration="7"))
        self.assertIn("not a video", self.check(code=1))


class DesignTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.client = MagicMock()
        self.client.agents.create.return_value.id = "agent"
        self.client.agents.sessions.create.return_value.id = "session"
        self.client.agents.sessions.turns.create.return_value.response_id = "turn"
        self.client.agents.sessions.get.return_value.active_response_id = None
        self.client.agents.sessions.turns.wait.return_value.usage = None
        self.files = ["clip.mp4", "index.html"]
        self.client.agents.sessions.artifacts.list.side_effect = lambda s: Box(
            data=[Box(original_name=n, artifact_id=n) for n in self.files])
        self.enterContext(patch.object(designer, "SarvamManagedAgents", return_value=self.client))
        self.upload = self.enterContext(patch.object(designer, "upload_skill"))
        self.upload.return_value.id = "skill"
        self.enterContext(patch.object(designer, "files", lambda: {"SKILL.md": b"one"}))
        self.enterContext(patch.object(designer.time, "sleep"))
        self.enterContext(patch.object(designer.requests, "get", return_value=MagicMock(content=b"data")))
        self.problem = self.enterContext(patch.object(designer, "problem", return_value=None))
        self.still = self.enterContext(patch.object(designer, "still", return_value=None))

    def design(self, count=2):
        scenes = [scene() for _ in range(count)]
        designer.design(self.root, self.root, scenes, "English", "Paper", "key")
        return [s["custom"] for s in scenes]

    def test_all_scenes_get_a_clip_and_sessions_are_deleted(self):
        self.assertEqual(self.design(), [True, True])
        self.assertEqual((self.root / "1.clip.mp4").read_bytes(), b"data")
        self.assertEqual(self.client.agents.sessions.delete.call_count, 2)

    def test_bad_or_missing_clip_uses_the_built_in_picture(self):
        self.problem.return_value = "it has the wrong size"
        with self.assertLogs(level="WARNING"):
            self.assertEqual(self.design(), [False, False])
        self.files = []
        with self.assertLogs(level="WARNING"):
            self.assertEqual(self.design(1), [False])

    def test_restart_goes_back_to_the_paid_session(self):
        (self.root / "0.session.json").write_text('["old session", "old turn", false]')
        self.assertEqual(self.design(1), [True])
        self.client.agents.sessions.create.assert_not_called()
        self.assertEqual(self.client.agents.sessions.turns.wait.call_args.args, ("old session", "old turn"))
        self.design(1)
        self.assertEqual(self.client.agents.sessions.turns.wait.call_count, 1)

    def test_agent_gets_one_chance_to_fix_a_clip(self):
        self.problem.side_effect = ["it has the wrong length", None]
        self.assertEqual(self.design(1), [True])
        sent = self.client.agents.sessions.turns.create.call_args_list
        self.assertEqual(len(sent), 2)
        self.assertIn("wrong length", sent[1].kwargs["input"])

    def test_still_clip_is_kept_when_the_fix_is_worse(self):
        self.still.return_value = "nothing moves from 1.0 to 4.0 seconds"
        self.problem.side_effect = [None, "it has the wrong size"]
        self.assertEqual(self.design(1), [True])

    def test_slow_agent_is_stopped_and_its_last_render_is_used(self):
        self.client.agents.sessions.turns.wait.side_effect = TimeoutError
        with self.assertLogs(level="WARNING"):
            self.assertEqual(self.design(1), [True])
        self.client.agents.sessions.turns.cancel.assert_called_once_with("session")

    def test_busy_session_is_tried_again(self):
        busy = designer.ConflictError.__new__(designer.ConflictError)
        call = MagicMock(side_effect=[busy, busy, "done"])
        with patch.object(designer.time, "sleep"):
            self.assertEqual(designer.patient(call), "done")
            with self.assertRaises(designer.ConflictError):
                designer.patient(MagicMock(side_effect=busy))

    def test_agent_is_reused_until_its_files_change(self):
        self.design(1)
        self.client.agents.get.return_value.id = "agent"
        self.assertEqual(designer.deploy(self.client, self.root), "agent")
        self.assertEqual(self.client.agents.create.call_count, 1)
        with patch.object(designer, "files", lambda: {"SKILL.md": b"two"}):
            designer.deploy(self.client, self.root)
        self.assertEqual(self.client.agents.create.call_count, 2)
        self.client.agents.delete.assert_called_once_with("agent")

    def test_agent_from_another_account_is_made_again(self):
        self.design(1)
        gone = NotFoundError.__new__(NotFoundError)
        self.client.agents.get.side_effect = gone
        designer.deploy(self.client, self.root)
        self.assertEqual(self.client.agents.create.call_count, 2)
        self.client.agents.delete.assert_not_called()

    def test_video_is_still_made_when_the_agent_cannot_be_set_up(self):
        self.client.agents.create.side_effect = RuntimeError
        with self.assertLogs(level="ERROR"):
            self.assertEqual(self.design(), [False, False])


class TimingTests(TestCase):
    def test_lines_start_when_the_voice_does(self):
        text = "LoRA freezes the original model. It adds small matrices beside the weights."
        plain = visuals.cues(text, 5, 8)
        moved = visuals.cues(text, 5, 8, [.7, plain[1]["start"] - 5 + .3, 7.9])
        self.assertAlmostEqual(moved[1]["start"], plain[1]["start"] + .3, places=2)
        self.assertEqual(moved[0]["end"], moved[1]["start"])
        self.assertEqual(moved[-1]["end"], plain[-1]["end"])

    def test_pause_far_from_a_line_is_ignored(self):
        text = "LoRA freezes the original model. It adds small matrices beside the weights."
        self.assertEqual(visuals.cues(text, 5, 8, [1.2]), visuals.cues(text, 5, 8))

    def test_custom_scene_leaves_room_for_the_clip(self):
        page = render.page([scene(custom=True)], "en-IN", "Paper", 14)
        self.assertIn('class="clip custom"', page)
        self.assertIn('<div class="stage"></div>', page)
        self.assertIn('class="bars"', render.page([scene()], "en-IN", "Paper", 14))


class FileTests(TestCase):
    def test_skill_has_every_file_the_agent_needs(self):
        found = designer.files()
        for name in ("SKILL.md", "starter.html", "setup.sh", "render.sh", "gsap.min.js", "anek-latin.woff2"):
            self.assertTrue(found[name])
        self.assertRegex(found["version.txt"].decode(), r"^\d+\.\d+\.\d+$")
