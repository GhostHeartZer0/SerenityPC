import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if base_dir not in sys.path:
    sys.path.insert(0, base_dir)

import main as app_mod


class TestVisionInlineNoLoop(unittest.TestCase):
    def _make_app(self, image_path, image_mode="auto", vision_model_path=""):
        app = app_mod.ChatbotApp.__new__(app_mod.ChatbotApp)
        app.state = {
            "running": False,
            "staged_attachments": [{"path": image_path, "type": "image", "name": os.path.basename(image_path)}],
            "staged_multimodal": None,
        }
        app.config = {"multimedia_handling": image_mode}
        app.model_paths = {"search": "fake_e4b.gguf", "vision_multimodal": vision_model_path}
        app.model_path = "fake_e4b.gguf"
        app.current_model_tier = "search"
        app.active_persona_level = 2
        app.loaded_persona_level = 2
        app.model = MagicMock()
        app.model.chat_handler = None
        app.user_input = MagicMock()
        app.depth_slider = MagicMock()
        app.depth_slider.get.return_value = 2
        app.script_dir = base_dir
        app.pending_task = None
        app.model_swap = MagicMock()
        app.initiate_vision_analysis = MagicMock()
        app._log_and_display = MagicMock()
        app._display_user_message = MagicMock()
        app._is_native_encoder_decoder_model = MagicMock(return_value=False)
        app._parse_and_stage_filename_imports = lambda s: s
        return app

    def test_failed_projector_in_native_mode_does_not_loop_model_swap(self):
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as img, \
             tempfile.NamedTemporaryFile(suffix=".mmproj", delete=False) as proj:
            img_path, proj_path = img.name, proj.name
        try:
            app = self._make_app(img_path, image_mode="native", vision_model_path="")
            app._ensure_chat_handler = MagicMock(return_value=False)
            app._find_projector_for_model = MagicMock(return_value=proj_path)

            mock_vh = MagicMock()
            mock_vh.prepare_vision_query.return_value = "describe this"
            with patch.object(app_mod.messagebox, "showerror") as mock_err, \
                 patch.object(app_mod, "VisionHandler", mock_vh):
                app.send_message(msg_override="describe this", skip_swap_check=False)

            app.model_swap.assert_not_called()
            mock_err.assert_called_once()
        finally:
            os.remove(img_path)
            os.remove(proj_path)

    def test_failed_projector_in_auto_mode_falls_back_to_vision_model_without_same_tier_swap(self):
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as img, \
             tempfile.NamedTemporaryFile(suffix=".mmproj", delete=False) as proj:
            img_path, proj_path = img.name, proj.name
        try:
            app = self._make_app(img_path, image_mode="auto", vision_model_path="fake_12b.gguf")
            app._ensure_chat_handler = MagicMock(return_value=False)
            app._find_projector_for_model = MagicMock(return_value=proj_path)

            mock_vh = MagicMock()
            mock_vh.prepare_vision_query.return_value = "describe this"
            with patch.object(app_mod, "VisionHandler", mock_vh):
                app.send_message(msg_override="describe this", skip_swap_check=False)

            app.model_swap.assert_not_called()
            app.initiate_vision_analysis.assert_called_once()
        finally:
            os.remove(img_path)
            os.remove(proj_path)

    def test_skip_swap_check_with_none_model_does_not_retrigger_model_swap(self):
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as img:
            img_path = img.name
        try:
            app = self._make_app(img_path, image_mode="native", vision_model_path="")
            app.model = None
            app._ensure_chat_handler = MagicMock(return_value=False)
            app._find_projector_for_model = MagicMock(return_value=None)

            app.send_message(msg_override="describe this", skip_swap_check=True)

            app.model_swap.assert_not_called()
        finally:
            os.remove(img_path)


if __name__ == "__main__":
    unittest.main()
