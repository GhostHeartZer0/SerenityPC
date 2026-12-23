import unittest
from unittest.mock import MagicMock, patch
import tkinter as tk
import re


class TestStopTokenAndPromptSafety(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()

    def tearDown(self):
        try:
            self.root.destroy()
        except Exception:
            pass

    def test_closers_patterns_do_not_contain_turn_stop_tokens(self):
        """Ensures stop tokens (<|im_end|>, <|endoftext|>, <｜end▁of▁sentence｜>, <|end|>) are not treated as thought closers."""
        from main import ChatbotApp
        app = MagicMock(spec=ChatbotApp)
        # Check source of main.py around closers_patterns
        with open("main.py", "r", encoding="utf-8") as f:
            src = f.read()

        m = re.search(r'closers_patterns\s*=\s*\[([\s\S]*?)\]', src)
        self.assertTrue(m, "closers_patterns should be defined in main.py")
        closers_content = m.group(1)
        self.assertNotIn("<|im_end|>", closers_content)
        self.assertNotIn("<|eom|>", closers_content)
        self.assertNotIn("<｜end▁of▁sentence｜>", closers_content)
        self.assertNotIn("<|end|>", closers_content)

    def test_direct_answer_with_im_end_does_not_trigger_synthesis(self):
        """When Qwen ends with <|im_end|>, it must be recognized as final answer, not empty thoughts."""
        response_text = "Here is the exact code you requested:\ndef add(a, b):\n    return a + b\n<|im_end|>"
        # Simulate scout & split logic in main.py
        closers_patterns = [
            r'<\/think>', r'<\/thought>', r'<\/\|think\|>', r'<\/\|thought\|>',
            r'\[\/THOUGHT\]', r'\[\/thought\]', r'\[\/thinking\]', r'\[\/reasoning\]', r'\[\/DRAFT\]',
            r'<\|channel>text', r'<\|channel>assistant', r'<\|channel\|>final', r'<\|channel\|>text', r'<\|channel\|>assistant',
            r'<channel\|>', r'<\/channel\|>',
            r'[\u27e7⟧]\s*<\/think>', r'[\u27e7⟧]',
            r'<\|start\|>assistant\s+to=user(?:<\|message\|>)?', r'to=user<\|message\|>',
            r'(?i)\n(?:Final Output|Final Polish|Grandmaster Verdict|Final Answer|Execution complete)[\s:]+'
        ]
        all_splits = []
        for tag_pattern in closers_patterns:
            for m in re.finditer(tag_pattern, response_text, re.IGNORECASE):
                all_splits.append(m.end())

        best_split = -1
        if all_splits:
            for split in all_splits:
                remaining = response_text[split:].strip()
                if re.search(r'<think>|<thought>|\[DRAFT\]|\[thinking\]|\[thought\]|\[reasoning\]|\[THOUGHT\]', remaining, re.IGNORECASE):
                    continue
                best_split = split
                break
            if best_split == -1:
                best_split = all_splits[-1]

        if best_split != -1:
            think_log = response_text[:best_split].strip()
            final_answer = response_text[best_split:].strip()
        else:
            has_thought_openers = bool(re.search(r'<think>|<thought>|\[DRAFT\]|\[thinking\]|\[thought\]|\[reasoning\]|\[THOUGHT\]', response_text, re.IGNORECASE))
            if has_thought_openers:
                think_log = response_text
                final_answer = ""
            else:
                think_log = ""
                final_answer = response_text.strip()

        # Clean tags
        tag_clean_pattern = r'(?i)<\|im_end\|?>|<\/think>'
        final_answer = re.sub(tag_clean_pattern, '', final_answer).strip()

        self.assertEqual(think_log, "")
        self.assertIn("def add(a, b):", final_answer)
        self.assertNotIn("<|im_end|>", final_answer)
        # Crucial check: think_log and not final_answer must be FALSE so synthesis does not fire
        synthesis_triggered = bool(think_log and not final_answer)
        self.assertFalse(synthesis_triggered, "Stop token should not trigger synthesis fallback restart")

    def test_tool_loop_suppresses_missing_required_args(self):
        """Calling tools like send_peer_message with empty args must be suppressed without restarting inference."""
        from main import ChatbotApp
        app = MagicMock(spec=ChatbotApp)
        app.config = {}
        app.tool_registry = MagicMock()
        app.stop_process = MagicMock()
        app.stop_process.is_set.return_value = False
        app.process_queue = MagicMock()
        app.active_persona_level = 2

        # Test tool loop guard directly
        full_resp = "Here is some info about peer messages: send_peer_message()"
        prompt_str = "Explain peer messages"
        params = {}

        result = ChatbotApp._run_tool_loop(app, full_resp, prompt_str, params)
        self.assertEqual(result, full_resp)
        # execute should not be called because args are empty for send_peer_message
        app.tool_registry.execute.assert_not_called()

    def test_run_blocking_inference_defaults_stream_to_ui_false(self):
        """_run_blocking_inference should not stream intermediate synthesis to chat UI unless requested."""
        import inspect
        from main import ChatbotApp
        sig = inspect.signature(ChatbotApp._run_blocking_inference)
        self.assertIn("stream_to_ui", sig.parameters)
        self.assertFalse(sig.parameters["stream_to_ui"].default)

    def test_chat_mark_protects_user_prompt(self):
        """user_prompt_end mark prevents deletion from wiping user prompt in chat_history."""
        hist = tk.Text(self.root)
        hist.pack()

        # Insert user prompt
        hist.insert(tk.END, "\nPrompt: ", ("user_lead",))
        start_idx = hist.index(tk.END + "-1c")
        hist.insert(tk.END, "Critical user prompt with hours of work\n", ("user",))
        end_idx = hist.index(tk.END + "-1c")

        hist.mark_set("user_prompt_start", start_idx)
        hist.mark_gravity("user_prompt_start", tk.LEFT)
        hist.mark_set("user_prompt_end", end_idx)
        hist.mark_gravity("user_prompt_end", tk.LEFT)
        hist.mark_set("response_start", end_idx)
        hist.mark_gravity("response_start", tk.LEFT)

        # Insert AI stream
        hist.insert(tk.END, "\n\nSerenity: Partial answer text", ("ai",))

        # Attempt rogue deletion from before user_prompt_end
        rogue_start = "1.0"
        if "user_prompt_end" in hist.mark_names() and hist.compare(rogue_start, "<", "user_prompt_end"):
            safe_start = hist.index("user_prompt_end")
        else:
            safe_start = rogue_start

        # Deletion using safe_start
        hist.delete(safe_start, tk.END)

        # Verify prompt is completely preserved
        content = hist.get("1.0", tk.END)
        self.assertIn("Critical user prompt with hours of work", content)
        self.assertNotIn("Partial answer text", content)

    def test_halt_process_commits_unsaved_turn(self):
        """Halting commits the prompt and partial response to self.messages so user never loses history."""
        from main import ChatbotApp
        app = MagicMock(spec=ChatbotApp)
        app.state = {"running": True, "was_halted": False}
        app.config = {"halt_behavior_mode": "off", "history_autosave_mode": "End"}
        app.stop_process = MagicMock()
        app.last_user_message = "Crucial prompt before halt"
        app.messages = []
        app.text_buffer = ""
        app.thought_stream_buffer = ""
        app.thinking_display = None
        app.chat_history = tk.Text(self.root)
        app.chat_history.insert("1.0", "Prompt: Crucial prompt before halt\nSerenity: Partial generation before halt")
        app.chat_history.mark_set("response_start", "2.0")
        app._get_persona_label = MagicMock(return_value="Serenity")
        app.save_history = MagicMock()

        ChatbotApp.halt_process(app)

        self.assertTrue(app.stop_process.set.called)
        self.assertEqual(len(app.messages), 2)
        self.assertEqual(app.messages[0]["role"], "user")
        self.assertEqual(app.messages[0]["content"], "Crucial prompt before halt")
        self.assertEqual(app.messages[1]["role"], "assistant")
        self.assertTrue(app.save_history.called)

    def test_restore_last_prompt_shortcut(self):
        """_restore_last_prompt correctly restores the last submitted prompt into user_input."""
        from main import ChatbotApp
        app = MagicMock(spec=ChatbotApp)
        app.user_input = tk.Text(self.root, undo=True)
        app._last_submitted_prompt = "My previous lengthy query"

        res = ChatbotApp._restore_last_prompt(app)
        self.assertEqual(res, 'break')
        self.assertEqual(app.user_input.get("1.0", tk.END).strip(), "My previous lengthy query")

    def test_up_arrow_with_numlock_does_not_revert_prompt(self):
        """Pressing Up with Windows Num Lock (state 0x0008) must not wipe typed progress."""
        from types import SimpleNamespace
        from main import ChatbotApp
        app = MagicMock(spec=ChatbotApp)
        app._slash_popup = None
        app.user_input = tk.Text(self.root, undo=True)
        app.user_input.insert("1.0", "Line 1\nLine 2 in progress")
        app._last_submitted_prompt = "Old previous prompt"

        event = SimpleNamespace(keysym="Up", state=0x0008)
        res = ChatbotApp._handle_input_key(app, event)
        self.assertIsNone(res)
        self.assertEqual(app.user_input.get("1.0", "end-1c"), "Line 1\nLine 2 in progress")

    def test_restore_last_prompt_preserves_draft_and_only_if_empty(self):
        """only_if_empty=True skips overwrite; Alt+Up stashes draft recoverable via _restore_prompt_draft."""
        from main import ChatbotApp
        app = MagicMock(spec=ChatbotApp)
        app.user_input = tk.Text(self.root, undo=True)
        app.user_input.insert("1.0", "Unsent draft progress")
        app._last_submitted_prompt = "Previous prompt"

        # Ctrl+Up (only_if_empty=True) must not overwrite non-empty draft
        self.assertIsNone(ChatbotApp._restore_last_prompt(app, only_if_empty=True))
        self.assertEqual(app.user_input.get("1.0", "end-1c"), "Unsent draft progress")

        # Alt+Up restores previous prompt but stashes draft
        self.assertEqual(ChatbotApp._restore_last_prompt(app), 'break')
        self.assertEqual(app.user_input.get("1.0", "end-1c"), "Previous prompt")
        self.assertEqual(app._stashed_prompt_draft, "Unsent draft progress")

        # Alt+Down restores stashed draft
        self.assertEqual(ChatbotApp._restore_prompt_draft(app), 'break')
        self.assertEqual(app.user_input.get("1.0", "end-1c"), "Unsent draft progress")

    def test_media_gen_mode_cycling_and_colors(self):
        """Media generation button cycles off -> image -> gif -> video -> off and updates colors/labels."""
        from main import ChatbotApp
        app = MagicMock(spec=ChatbotApp)
        app.config = {"media_gen_mode": "off"}
        app.media_gen_button = MagicMock()
        app._get_media_gen_label = lambda: ChatbotApp._get_media_gen_label(app)
        app._get_media_gen_color = lambda: ChatbotApp._get_media_gen_color(app)

        self.assertEqual(ChatbotApp._get_media_gen_label(app), "🎨 Gen:\nOFF")
        self.assertEqual(ChatbotApp._get_media_gen_color(app), "#888888")

        ChatbotApp.toggle_media_gen_mode(app)
        self.assertEqual(app.config["media_gen_mode"], "image")
        self.assertEqual(ChatbotApp._get_media_gen_label(app), "🎨 Gen:\nIMG")
        self.assertEqual(ChatbotApp._get_media_gen_color(app), "#00ffcc")

        ChatbotApp.toggle_media_gen_mode(app)
        self.assertEqual(app.config["media_gen_mode"], "gif")
        self.assertEqual(ChatbotApp._get_media_gen_label(app), "🎞️ Gen:\nGIF")
        self.assertEqual(ChatbotApp._get_media_gen_color(app), "#ff77ff")

        ChatbotApp.toggle_media_gen_mode(app)
        self.assertEqual(app.config["media_gen_mode"], "video")
        self.assertEqual(ChatbotApp._get_media_gen_label(app), "🎬 Gen:\nVID")
        self.assertEqual(ChatbotApp._get_media_gen_color(app), "#00ff66")

        ChatbotApp.toggle_media_gen_mode(app)
        self.assertEqual(app.config["media_gen_mode"], "off")

    def test_generate_video_tool_loop_and_validation(self):
        """generate_video is recognized in _run_tool_loop and suppressed when prompt is empty."""
        from main import ChatbotApp
        app = MagicMock(spec=ChatbotApp)
        app.config = {}
        app.tool_registry = MagicMock()
        app.stop_process = MagicMock()
        app.stop_process.is_set.return_value = False
        app.process_queue = MagicMock()
        app.active_persona_level = 2

        # 1. Empty args should be suppressed
        empty_resp = "generate_video()"
        res1 = ChatbotApp._run_tool_loop(app, empty_resp, "make video", {})
        self.assertEqual(res1, empty_resp)
        app.tool_registry.execute.assert_not_called()

        # 2. Valid prompt arg should invoke tool_registry.execute("generate_video", {"prompt": "neon city"})
        app._run_tool_loop = lambda *a, **kw: ChatbotApp._run_tool_loop(app, *a, **kw)
        app.tool_registry.execute.return_value = "Video generated at Media/out.mp4"
        app._run_blocking_inference.return_value = "Here is your neon city video."
        valid_resp = 'generate_video("neon city")'
        res2 = ChatbotApp._run_tool_loop(app, valid_resp, "make video", {})
        app.tool_registry.execute.assert_called_once_with("generate_video", {"prompt": "neon city"})
        self.assertEqual(res2, "Here is your neon city video.")

    def test_clean_latex_artifacts_stray_slash_n(self):
        """_clean_latex_artifacts converts stray literal '/n' tokens surrounded by whitespace into newlines."""
        from main import ChatbotApp
        app = MagicMock(spec=ChatbotApp)
        cleaned = ChatbotApp._clean_latex_artifacts(app, "Line one /n Line two")
        self.assertEqual(cleaned, "Line one \n Line two")
        # Path like C:/new/node should not be touched
        path_str = "Check path C:/new/node for details"
        self.assertEqual(ChatbotApp._clean_latex_artifacts(app, path_str), path_str)

    def test_load_secret_model_event_respects_auto_load_config(self):
        """_load_secret_model_event only calls model_swap if auto_load_on_unleash is True."""
        from main import ChatbotApp
        app = MagicMock(spec=ChatbotApp)
        app.depth_slider = MagicMock()
        app.config = {"auto_load_on_unleash": False}

        ChatbotApp._load_secret_model_event(app)
        self.assertEqual(app.active_persona_level, 7)
        app.model_swap.assert_not_called()

        app.config["auto_load_on_unleash"] = True
        ChatbotApp._load_secret_model_event(app)
        app.model_swap.assert_called_once_with(target_level=7)

    def test_extended_kv_cache_types_in_source(self):
        """Verify q6_0, turbo3_tcq, and turbo2_tcq are present in UNIVERSAL_KV in main.py."""
        with open("main.py", "r", encoding="utf-8") as f:
            src = f.read()
        self.assertIn('"q6_0"', src)
        self.assertIn('"turbo3_tcq"', src)
        self.assertIn('"turbo2_tcq"', src)

    def test_gemma4_unquoted_key_and_windows_path_tool_call(self):
        """Gemma-4 <|tool_call>call:read_file{path:"C:\\..."} with unquoted keys & raw backslashes parses and executes."""
        from System.tool_registry import GemmaToolRegistry
        from main import ChatbotApp

        app = MagicMock(spec=ChatbotApp)
        app.config = {}
        tr = GemmaToolRegistry(app)
        repro = (
            'User wants to read a specific file: `"C:\\Users\\ccrg6\\Desktop\\Hub\\Serenities\\SerenityPC\\TODO.txt"`.'
            'The available tool for reading files is `read_file(path: str)`.'
            'I will call `read_file` with the provided path.'
            '<|tool_call>call:read_file{path:"C:\\Users\\ccrg6\\Desktop\\Hub\\Serenities\\SerenityPC\\TODO.txt"}'
        )
        calls = tr.parse_tool_calls(repro)
        self.assertEqual(
            calls,
            [("read_file", {"path": r"C:\Users\ccrg6\Desktop\Hub\Serenities\SerenityPC\TODO.txt"})],
        )

        # Verify \t / \n in Windows paths and Gemma-4 <|"|> delimiters are preserved verbatim
        delim_call = '<|tool_call>call:read_file{path:<|"|>C:\\test\\notes.txt<|"|>}'
        self.assertEqual(
            tr.parse_tool_calls(delim_call),
            [("read_file", {"path": r"C:\test\notes.txt"})],
        )

        # End-to-end _run_tool_loop execution
        app.tool_registry = tr
        app.stop_process = MagicMock()
        app.stop_process.is_set.return_value = False
        app.process_queue = MagicMock()
        app.active_persona_level = 2
        app._run_tool_loop = lambda *a, **kw: ChatbotApp._run_tool_loop(app, *a, **kw)
        app._run_blocking_inference.return_value = "Here is TODO.txt content."
        with patch.object(tr, "execute", return_value="# SerenityPC TODO List") as mock_exec:
            res = ChatbotApp._run_tool_loop(app, repro, [{"role": "user", "content": "read TODO.txt"}], {})
        mock_exec.assert_called_once_with(
            "read_file", {"path": r"C:\Users\ccrg6\Desktop\Hub\Serenities\SerenityPC\TODO.txt"}
        )
        self.assertEqual(res, "Here is TODO.txt content.")

    def test_windows_drive_letter_not_split_as_kwarg_and_terminal_cwd(self):
        """Windows drive letters (C:\\) inside terminal commands/paths never fracture into {'C': '...'} and cwd executes cleanly."""
        import os
        from System.tool_registry import GemmaToolRegistry
        from main import ChatbotApp

        app = MagicMock(spec=ChatbotApp)
        app.config = {"expanded_file_access": True}
        tr = GemmaToolRegistry(app)

        target_dir = r"C:\Users\ccrg6\Desktop\Hub\Serenities\Environment M\Training Station\GGUForge"

        # 1. Gemma-4 <|"|> delimiters wrapping inner quotes + Windows drive path
        gemma_delim_cmd = (
            '<|tool_call>call:run_terminal_command'
            f'{{command:<|"|>dir "{target_dir}"<|"|>}}'
        )
        self.assertEqual(
            tr.parse_tool_calls(gemma_delim_cmd),
            [("run_terminal_command", {"command": f'dir "{target_dir}"'})],
        )

        # 2. Escaped inner quotes + raw single backslashes
        escaped_cmd = (
            '<|tool_call>call:run_terminal_command'
            f'{{command:"dir \\"{target_dir}\\""}}'
        )
        self.assertEqual(
            tr.parse_tool_calls(escaped_cmd),
            [("run_terminal_command", {"command": f'dir "{target_dir}"'})],
        )

        # 3. Unescaped inner quotes fallback (previously fractured into {'command': 'dir ', 'C': '\\Users...'})
        unescaped_cmd = (
            '<|tool_call>call:run_terminal_command'
            f'{{command:"dir "{target_dir}""}}'
        )
        parsed_unescaped = tr.parse_tool_calls(unescaped_cmd)
        self.assertEqual(len(parsed_unescaped), 1)
        self.assertNotIn("C", parsed_unescaped[0][1])
        self.assertEqual(parsed_unescaped[0], ("run_terminal_command", {"command": f'dir "{target_dir}"'}))

        # 4. Dedicated cwd parameter in tag call, JSON container, and Python PTC
        cwd_tag = f'<|tool_call>call:run_terminal_command{{command:"dir /s /b", cwd:"{target_dir}"}}'
        self.assertEqual(
            tr.parse_tool_calls(cwd_tag),
            [("run_terminal_command", {"command": "dir /s /b", "cwd": target_dir})],
        )

        cwd_json = f'<tool_call>{{"name": "run_terminal_command", "arguments": {{"command": "dir /b", "cwd": "{target_dir}"}}}}</tool_call>'
        self.assertEqual(
            tr.parse_tool_calls(cwd_json),
            [("run_terminal_command", {"command": "dir /b", "cwd": target_dir})],
        )

        cwd_ptc = f"run_terminal_command(command='dir /b', cwd='{target_dir}')"
        self.assertEqual(
            tr.parse_tool_calls(cwd_ptc),
            [("run_terminal_command", {"command": "dir /b", "cwd": target_dir})],
        )

        # 5. Schema exposes cwd (with PowerShell guidance) and handler forwards target_cwd
        term_def = next(t["function"] for t in tr.get_definitions(level=2) if t["function"]["name"] == "run_terminal_command")
        self.assertIn("cwd", term_def["parameters"]["properties"])
        self.assertIn("PowerShell", term_def["description"])
        repo_cwd = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        app._confirm_terminal_command = MagicMock(return_value=True)
        app.run_terminal_drawer_command = MagicMock(return_value="tool_registry.py")
        # Tier 1 read-only workspace command auto-allows without popup and forwards target_cwd
        out = tr.execute("run_terminal_command", {"command": "Get-ChildItem -Name", "cwd": repo_cwd})
        self.assertEqual(out, "tool_registry.py")
        app._confirm_terminal_command.assert_not_called()
        app.run_terminal_drawer_command.assert_called_once_with("Get-ChildItem -Name", cwd=repo_cwd)
        # Non-Tier-1 command routes through _confirm_terminal_command with target_cwd
        app.run_terminal_drawer_command.reset_mock()
        out2 = tr.execute("run_terminal_command", {"command": 'Write-Output "hi"', "cwd": repo_cwd})
        self.assertEqual(out2, "tool_registry.py")
        app._confirm_terminal_command.assert_called_once_with('Write-Output "hi"', repo_cwd)
        app.run_terminal_drawer_command.assert_called_once_with('Write-Output "hi"', cwd=repo_cwd)

    def test_list_directory_header_and_ellipsis_path_recovery(self):
        """list_directory prepends Directory header and read_file resolves '.../file.json' safely against listed dirs."""
        import os
        import tempfile
        from System.tool_registry import GemmaToolRegistry

        repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        tmp_parent = os.path.join(repo_root, ".tmp")
        os.makedirs(tmp_parent, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=tmp_parent) as tmp_dir:
            summary_p = os.path.join(tmp_dir, "moe_dual_refined_summary.json")
            with open(summary_p, "w", encoding="utf-8") as f:
                f.write('{"experts": 4, "status": "verified"}')
            env_p = os.path.join(tmp_dir, ".env")
            with open(env_p, "w", encoding="utf-8") as f:
                f.write("SECRET_TOKEN=blocked")

            app = MagicMock()
            app.script_dir = repo_root
            app.config = {"expanded_file_access": True}
            app.active_persona_level = 2
            tr = GemmaToolRegistry(app)

            ls_out = tr.execute("list_directory", {"path": tmp_dir})
            self.assertTrue(ls_out.startswith(f"Directory: {tmp_dir}\n"))
            self.assertIn("moe_dual_refined_summary.json", ls_out)
            self.assertEqual(tr._last_listed_dirs[0], os.path.realpath(tmp_dir))

            read_ok = tr.execute("read_file", {"path": ".../moe_dual_refined_summary.json"})
            self.assertIn('"experts": 4', read_ok)

            # Sensitive files must stay blocked even via ellipsis recovery
            read_env = tr.execute("read_file", {"path": ".../.env"})
            self.assertIn("SECURITY RESTRICTION", read_env)

            # Unresolvable ellipsis gives explicit full-path hint
            read_miss = tr.execute("read_file", {"path": ".../missing_xyz.json"})
            self.assertIn("Notice:", read_miss)
            self.assertIn("verbatim", read_miss)

    def test_run_tool_loop_multi_call_cache_full_query_and_override(self):
        """_run_tool_loop executes multiple calls, deduplicates via tool_cache, preserves full query, and emits T1 UI events."""
        from System.tool_registry import GemmaToolRegistry
        from main import ChatbotApp

        app = MagicMock(spec=ChatbotApp)
        app.config = {}
        app.active_persona_level = 2
        app.model_path = "gemma-4.gguf"
        app.stop_process = MagicMock()
        app.stop_process.is_set.return_value = False
        app.process_queue = MagicMock()
        tr = GemmaToolRegistry(app)
        app.tool_registry = tr
        app._run_tool_loop = lambda *a, **kw: ChatbotApp._run_tool_loop(app, *a, **kw)

        seen_prompts = []
        def _fake_infer(msgs, params):
            seen_prompts.append(msgs)
            if len(seen_prompts) == 1:
                # Try repeating identical cached call
                return '<|tool_call>call:read_file{path:"a.txt"}'
            return "Final grounded answer."

        app._run_blocking_inference = _fake_infer
        cache = {}
        evidence = []
        long_prompt = r'Query: C:\Users\demo\GGUForge deep dive. ' + ("context " * 400)
        first_resp = '<|tool_call>call:list_directory{path:"C:\\dir"}\n<|tool_call>call:read_file{path:"a.txt"}'

        with patch.object(tr, "execute", side_effect=["Directory: C:\\dir\n[FILE] a.txt", "Alpha contents"]) as mock_exec:
            res = ChatbotApp._run_tool_loop(
                app,
                first_resp,
                long_prompt,
                {},
                system_prompt_override="CUSTOM DEEP COOK SYS",
                tool_cache=cache,
                original_query=r'C:\Users\demo\GGUForge deep dive',
                collect_evidence=evidence,
                nested_cyc_tag="dc_cycle_1_0",
            )

        self.assertEqual(res, "Final grounded answer.")
        # Only 2 real executions (the repeated read_file("a.txt") hit tool_cache!)
        self.assertEqual(mock_exec.call_count, 2)
        self.assertEqual(len(evidence), 2)
        # system_prompt_override preserved (no [DIRECT STRIKE] hijack) and original_query kept at top
        self.assertEqual(seen_prompts[0][0]["content"], "CUSTOM DEEP COOK SYS")
        self.assertIn(r'C:\Users\demo\GGUForge deep dive', seen_prompts[0][1]["content"])
        self.assertNotIn("[DIRECT STRIKE]", seen_prompts[0][0]["content"])
        # T1 dropdown queue events emitted
        emitted_statuses = [c.args[0].get("status") for c in app.process_queue.put.call_args_list if c.args]
        self.assertIn("tool_call_start", emitted_statuses)
        self.assertIn("tool_call_done", emitted_statuses)

    def test_balanced_nested_braces_multiline_ptc_and_postorder_chaining(self):
        """Parser handles nested JSON/code braces in Gemma tag calls, nested brackets in [TOOL_CALLS], and prose + multiline PTC."""
        from System.tool_registry import GemmaToolRegistry

        # 1. Gemma tag call with nested JSON braces inside content + second chained call in same turn
        gemma_chain = (
            '<|tool_call>call:write_file{path:"out.json", content:<|"|>{"alpha": {"nested": [1, 2]}, "ok": true}<|"|>}<tool_call|>'
            '<|tool_call>call:read_file{path:"out.json"}<tool_call|>'
        )
        parsed_gemma = GemmaToolRegistry.parse_tool_calls_static(gemma_chain)
        self.assertEqual(
            parsed_gemma,
            [
                ("write_file", {"path": "out.json", "content": '{"alpha": {"nested": [1, 2]}, "ok": true}'}),
                ("read_file", {"path": "out.json"}),
            ],
        )

        # 2. Mistral [TOOL_CALLS] with nested array inside arguments
        mistral_nested = '[TOOL_CALLS] [{"name": "control_rgb", "arguments": {"color": [255, 128, 0], "style": "Steady"}}, {"name": "get_system_stats", "arguments": {}}]'
        parsed_mistral = GemmaToolRegistry.parse_tool_calls_static(mistral_nested)
        self.assertEqual(
            parsed_mistral,
            [
                ("control_rgb", {"color": [255, 128, 0], "style": "Steady"}),
                ("get_system_stats", {}),
            ],
        )

        # 3. Prose mixed with multi-line + nested-paren Python PTC calls (no code fences)
        prose_ptc = (
            "Checking directory and reading target files:\n"
            "ls(\n    path='System'\n)\n"
            "web_search(\n    query='Gemma 4 (26B) tool chaining'\n)"
        )
        parsed_ptc = GemmaToolRegistry.parse_tool_calls_static(prose_ptc)
        self.assertEqual(
            parsed_ptc,
            [
                ("list_directory", {"path": "System"}),
                ("web_search", {"query": "Gemma 4 (26B) tool chaining"}),
            ],
        )

        # 4. Nested Python call executes inner dependency before outer call (post-order)
        nested_code = "```python\nwrite_file('copy.txt', read_file('orig.txt'))\n```"
        parsed_nested = GemmaToolRegistry.parse_tool_calls_static(nested_code)
        self.assertEqual(parsed_nested[0][0], "read_file")
        self.assertEqual(parsed_nested[1][0], "write_file")

    def test_stop_strings_heal_tool_call_closer_for_multi_tool_turns(self):
        """_get_inference_params strips <tool_call|> (which truncates multi-tool turns) and keeps <|tool_response>."""
        from main import ChatbotApp

        app = MagicMock(spec=ChatbotApp)
        app.current_model_tier = "search"
        app.active_persona_level = 2
        app.model_path = "gemma-4-26B-it.gguf"
        app.config = {"dynamic_params_enabled": False, "reasoning_strength": "medium", "thinking_checkbox": True}
        app.params = {}
        app.stop_strings_config = {"search": "<|turn>, <turn|>, <tool_call|>, <tool_response|>, <eos>"}
        app.temp_config = {"search": 0.7}
        app.top_p_config = {"search": 0.95}
        app.min_p_config = {"search": 0.05}
        app.repeat_penalty_config = {"search": 1.1}
        app.frequency_penalty_config = {"search": 0.0}
        app.presence_penalty_config = {"search": 0.0}
        app.top_k_config = {"search": 64}
        app._get_effective_context_size = MagicMock(return_value=16384)
        app.load_params = MagicMock()

        inf = ChatbotApp._get_inference_params(app)
        self.assertNotIn("<tool_call|>", inf["stop"])
        self.assertIn("<|tool_response>", inf["stop"])
        self.assertIn("<turn|>", inf["stop"])

    def test_multi_hop_chaining_native_tool_messages_and_anti_hesitation(self):
        """Verifies 3-hop chaining, native GGUF tool_calls/role:tool formatting, thought isolation, and mid-chain hesitation recovery."""
        from System.tool_registry import GemmaToolRegistry
        from main import ChatbotApp

        app = MagicMock(spec=ChatbotApp)
        app.config = {}
        app.active_persona_level = 2
        app.model_path = "gemma-4-26B.gguf"
        app.stop_process = MagicMock()
        app.stop_process.is_set.return_value = False
        app.process_queue = MagicMock()

        # Simulate GGUF model with native Jinja tool_calls + tool_response support
        fake_model = MagicMock()
        fake_model.chat_handler = None
        fake_model.metadata = {"tokenizer.chat_template": "{% if message.get('tool_calls') %}<|tool_response>{% endif %}"}
        app.model = fake_model

        tr = GemmaToolRegistry(app)
        app.tool_registry = tr
        app._detect_any_tool_calls = lambda c: ChatbotApp._detect_any_tool_calls(app, c)
        app._run_tool_loop = lambda *a, **kw: ChatbotApp._run_tool_loop(app, *a, **kw)

        captured_msgs = []
        responses = iter([
            # Hop 1 output: model hesitates instead of reading discovered files!
            "Found files in directory.<channel|>Would you like me to read alpha.txt and beta.txt now?",
            # Hesitation recovery output: model immediately chains parallel read_file calls!
            "Reading both files now.<channel|><|tool_call>call:read_file{path:\"alpha.txt\"}<tool_call|><|tool_call>call:read_file{path:\"beta.txt\"}<tool_call|>",
            # Hop 2 output: model chains a third action (write_file) before finishing!
            "Writing combined summary.<channel|><|tool_call>call:write_file{path:\"summary.txt\", content:\"A+B\"}<tool_call|>",
            # Hop 3 output: final synthesis with prefilled thought channel
            "All steps verified.<channel|>Summary written to summary.txt combining alpha and beta.",
        ])
        def _fake_infer(msgs, params):
            captured_msgs.append(msgs)
            return next(responses)

        app._run_blocking_inference = _fake_infer
        init_msgs = [{"role": "system", "content": "Sys"}, {"role": "user", "content": "Inspect dir, read files, write summary.txt"}]
        init_out = '<|channel>thought\nListing dir first.<channel|><|tool_call>call:list_directory{path:"."}<tool_call|>'

        with patch.object(
            tr,
            "execute",
            side_effect=[
                "Directory: .\n[FILE] alpha.txt\n[FILE] beta.txt",
                "Alpha data",
                "Beta data",
                "Success: Wrote 3 chars to summary.txt",
            ],
        ) as mock_exec:
            final_raw = ChatbotApp._run_tool_loop(app, init_out, init_msgs, {})

        # All 4 tool calls executed across 3 chained hops despite mid-chain hesitation!
        self.assertEqual(mock_exec.call_count, 4)
        # Native assistant tool_calls + role:tool messages emitted with reasoning_content isolated
        first_hop_msgs = captured_msgs[0]
        asst_tc = first_hop_msgs[2]
        tool_r = first_hop_msgs[3]
        self.assertEqual(asst_tc["role"], "assistant")
        self.assertEqual(asst_tc["reasoning_content"], "Listing first." if False else "Listing dir first.")
        self.assertEqual(asst_tc["tool_calls"][0]["function"]["name"], "list_directory")
        self.assertEqual(tool_r["role"], "tool")
        self.assertIn("alpha.txt", tool_r["content"])

        # Final thought vs visible response cleanly separable with zero thought leakage
        thought_part, visible_part = ChatbotApp._split_step_thought_and_visible(final_raw)
        self.assertEqual(thought_part, "All steps verified.")
        self.assertEqual(visible_part, "Summary written to summary.txt combining alpha and beta.")

    def test_user_denied_never_triggers_hesitation_retry(self):
        """When run_terminal_command returns [USER DENIED], anti-hesitation gate must NOT auto-retry."""
        from System.tool_registry import GemmaToolRegistry
        from main import ChatbotApp

        app = MagicMock(spec=ChatbotApp)
        app.config = {}
        app.active_persona_level = 2
        app.model_path = "qwen.gguf"
        app.model = None
        app.stop_process = MagicMock()
        app.stop_process.is_set.return_value = False
        app.process_queue = MagicMock()
        tr = GemmaToolRegistry(app)
        app.tool_registry = tr
        app._detect_any_tool_calls = lambda c: ChatbotApp._detect_any_tool_calls(app, c)
        app._run_tool_loop = lambda *a, **kw: ChatbotApp._run_tool_loop(app, *a, **kw)
        app._run_blocking_inference = MagicMock(return_value="Shall I run a different check instead?")

        with patch.object(tr, "execute", return_value="[USER DENIED] User declined executing terminal command 'dir'."):
            out = ChatbotApp._run_tool_loop(app, "run_terminal_command(command='dir')", [{"role": "user", "content": "run dir"}], {})

        # Inference called only once (no hesitation retry after [USER DENIED])
        self.assertEqual(app._run_blocking_inference.call_count, 1)
        self.assertEqual(out, "Shall I run a different check instead?")


if __name__ == "__main__":
    unittest.main()
