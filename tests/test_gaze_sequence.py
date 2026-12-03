import json
import unittest
from unittest.mock import patch

import pandas as pd
from streamlit.testing.v1 import AppTest

from src.components import content_editor
from src.models.actions import MultiGazeValue


class GazeSequenceTest(unittest.TestCase):
    def render(self, steps, edits=None):
        with patch.object(content_editor.st, "data_editor", side_effect=lambda data, **_: pd.DataFrame(edits) if edits is not None else data), \
             patch.object(content_editor.st, "checkbox", return_value=True), \
             patch.object(content_editor.st, "error"):
            return content_editor.render_gaze_sequence({"gaze_targets": steps, "loop": True}, "test")

    def test_round_trip_and_legacy_ids(self):
        steps = [{"user_id": "7", "duration": 0}, {"target": "group", "duration": 20},
                 {"target": [4, 9, 4], "duration": 30}, {"user_id": "{{speaker}}", "duration": 5}]
        MultiGazeValue(gaze_targets=steps)
        self.assertEqual(self.render(steps), {"gaze_targets": [{"target": 7, "duration": 0}, *steps[1:]], "loop": True})

    def test_edits_accept_only_supported_targets(self):
        for text in ["Group", "[]", "[1,true]", "[-2]", "0.5", "2147483648", '"7"']:
            with self.subTest(text=text):
                self.assertIsNone(self.render([], {"target": [text], "duration": [1]}))
        self.assertEqual(self.render([], {"target": ["[0,2]", "group"], "duration": [100, 50]})["gaze_targets"],
                         [{"target": [0, 2], "duration": 100}, {"target": "group", "duration": 50}])


    def test_empty_editor_and_existing_sequence_render(self):
        for steps in ([], [{"target": [7, 12], "duration": 100}, {"target": "group", "duration": 25}]):
            app = AppTest.from_string(
                "import streamlit as st\nfrom src.components.content_editor import render_gaze_sequence\n"
                f"st.json(render_gaze_sequence({{'gaze_targets': {steps!r}}}, 'seq'))"
            ).run()
            self.assertFalse(app.exception)
            self.assertEqual(json.loads(app.json[0].value)["gaze_targets"], steps)

    def test_task_builder_applies_mixed_sequence_to_working_task(self):
        app = AppTest.from_file("views/task_builder.py").run()
        templates = app.selectbox[0]
        templates.select(next(option for option in templates.options if option.startswith("Complex -"))).run()
        app.button(key="btn_11").click().run()
        rows = pd.DataFrame({"target": ["7", "group", "[4, 9]"], "duration": [10, 20, 30]})
        with patch("streamlit.data_editor", return_value=rows):
            next(button for button in app.button if button.label == "Apply gaze sequence").click().run()
        self.assertFalse(app.exception)
        action = next(a for a in app.session_state["working_task"]["actions"] if a["action_id"] == 11)
        self.assertEqual(action["action_content"][0]["value"], {
            "gaze_targets": [{"target": 7, "duration": 10}, {"target": "group", "duration": 20},
                             {"target": [4, 9], "duration": 30}],
            "loop": True,
        })
