import json
import unittest
from unittest.mock import patch

import pandas as pd
import streamlit as st
from streamlit.testing.v1 import AppTest

from src.components import content_editor
from src.models.actions import MultiGazeValue
from src.services.import_export import ImportExportService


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
        self.assertEqual(self.render(steps), [{"gaze_targets": [{"target": 7, "duration": 0}, *steps[1:]], "loop": True}])

    def test_edits_accept_only_supported_targets(self):
        for text in ["Group", "[]", "[1,true]", "[-2]", "0.5", "2147483648", '"7"']:
            with self.subTest(text=text):
                self.assertIsNone(self.render([], {"target": [text], "duration": [1]}))
        self.assertEqual(self.render([], {"target": ["[0,2]", "group"], "duration": [100, 50]})[0]["gaze_targets"],
                         [{"target": [0, 2], "duration": 100}, {"target": "group", "duration": 50}])


    def test_empty_editor_and_existing_sequence_render(self):
        for steps in ([], [{"target": [7, 12], "duration": 100}, {"target": "group", "duration": 25}]):
            app = AppTest.from_string(
                "import streamlit as st\nfrom src.components.content_editor import render_gaze_sequence\n"
                f"st.json(render_gaze_sequence({{'gaze_targets': {steps!r}}}, 'seq'))"
            ).run()
            self.assertFalse(app.exception)
            self.assertEqual(json.loads(app.json[0].value)[0]["gaze_targets"], steps)

    def test_task_export_reopens_in_content_editor(self):
        app = AppTest.from_file("views/task_builder.py").run()
        templates = app.selectbox[0]
        templates.select(next(option for option in templates.options if option.startswith("Complex -"))).run()
        app.button(key="btn_11").click().run()
        rows = pd.DataFrame({"target": ["7", "group", "[4, 9]"], "duration": [10, 20, 30]})
        with patch("streamlit.data_editor", return_value=rows), patch.object(st, "download_button") as download:
            next(button for button in app.button if button.label == "Apply gaze sequence").click().run()
        self.assertFalse(app.exception)
        task = json.loads(download.call_args.kwargs["data"])
        action = next(a for a in task["actions"] if a["action_id"] == 11)
        blocks = action["action_content"]
        self.assertEqual(blocks[0]["value"], [{
            "gaze_targets": [{"target": 7, "duration": 10}, {"target": "group", "duration": 20},
                             {"target": [4, 9], "duration": 30}],
            "loop": True,
        }])
        reopened = AppTest.from_string(
            "import streamlit as st\nfrom src.components.content_editor import _render_gaze_content\n"
            f"st.json(_render_gaze_content({blocks!r}, 'reopened'))"
        ).run()
        self.assertFalse(reopened.exception)
        self.assertFalse(reopened.error)
        self.assertEqual(json.loads(reopened.json[0].value), blocks)

    def test_export_of_untouched_legacy_content(self):
        sequence = {"gaze_targets": [{"user_id": "7", "duration": 100}], "loop": True}
        block = {"value_type": "JSON_GAZE_MULTI_INDIVIDUAL", "value": sequence, "metainfo": "saved"}
        exporter = ImportExportService()
        task = {"actions": [{"action_content": [block]}]}
        exported = json.loads(exporter.export_json(task))
        self.assertEqual(exported["actions"][0]["action_content"], [{**block, "value": [sequence]}])
        self.assertEqual(json.loads(exporter.export_json(exported)), exported)
        self.assertEqual(block["value"], sequence)

    def test_converse_and_gaze_insertion_in_goal_and_content_modes(self):
        for mode in ("🎯 Goal", "📄 Content"):
            with self.subTest(mode=mode):
                app = AppTest.from_file("views/task_builder.py").run()
                templates = app.selectbox[0]
                templates.select(next(option for option in templates.options if option.startswith("Complex -"))).run()
                app.button(key="btn_11").click().run()
                app.button(key="ins_after_11").click().run()
                app.selectbox(key="block_type_11").select("Converse & Gaze").run()
                app.radio(key="action_mode_11").set_value(mode).run()

                if mode == "🎯 Goal":
                    app.text_input(key="goal_id_11").set_value("greet")
                    app.text_area(key="goal_desc_11").set_value("Greet the participants.")
                else:
                    app.text_area(key="block_field_11_tts").set_value("Hello!")
                    app.selectbox(key="block_field_11_voice_genre").select("question")

                app.button(key="confirm_insert_11").click().run()
                self.assertFalse(app.exception)
                actions = app.session_state["working_task"]["actions"]
                converse, gaze = actions[11:13]
                self.assertEqual(converse["action_type"], "HARU_CONVERSATE")
                self.assertEqual(gaze["action_type"], "HARU_GAZE")
                self.assertEqual(gaze["bond_action_ids"], [converse["action_id"]])
                self.assertEqual(gaze["action_arguments"]["gaze_arguments"]["gaze_mode"], "GROUP")
                if mode == "🎯 Goal":
                    self.assertEqual(json.loads(converse["action_goal"])["id"], "greet")
                    self.assertEqual(converse["action_content"], [])
                else:
                    speech = converse["action_content"][0]["value"][0]["tts"]
                    self.assertEqual(speech, '<usel genre="question"> Hello! </usel>')
