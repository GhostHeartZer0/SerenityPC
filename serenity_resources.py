# serenity_resources.py
# Stores static configurations, themes, color overrides, customizable subagent profiles,
# and truth-hunted persona/orchestration prompts for SerenityPC.

import os
import sys
import json
import colorsys
from typing import Dict, Any, Optional

if getattr(sys, 'frozen', False):
    BASE_DIR = getattr(sys, '_MEIPASS', os.path.dirname(sys.executable))
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

SYSTEM_DIR = os.path.join(BASE_DIR, "System")
MEDIA_DIR = os.path.join(SYSTEM_DIR, "Media")
LIVE_DIR = os.path.join(BASE_DIR, "Live")
TOOLS_DIR = os.path.join(BASE_DIR, "Tools")
DOCS_DIR = os.path.join(BASE_DIR, "Docs")
SUBAGENTS_CONFIG_PATH = os.path.join(SYSTEM_DIR, "subagents.json")

# Core App Assets
APP_ICON = os.path.join(SYSTEM_DIR, "serenity.ico")
LIVE_ICON = os.path.join(MEDIA_DIR, "transcendent_serenity.png")

# --- THEME PRESETS & TEXTURE STYLES ---
THEMES = {
    "apex": {
        "name": "Apex",
        "bg_color": "#1b1b1f",
        "fg_color": "#ff6a00",
        "widget_bg_color": "#222228",
        "button_bg_color": "#24201c",
        "button_active_color": "#382e24",
        "trim_color": "#b84700",
        "electric_blue": "#ff6a00",
        "midnight_blue": "#141417",
        "accent_highlight": "#ff7700",
        "accent_secondary": "#b84700",
        "chat_bg_color": "#1f1f25",
        "chat_fg_color": "#ff7700"
    },
    "goth": {
        "name": "Goth",
        "bg_color": "#000000",
        "fg_color": "#FF1A14",
        "widget_bg_color": "#000000",
        "button_bg_color": "#160101",
        "button_active_color": "#3B0303",
        "trim_color": "#8a0303",
        "electric_blue": "#FF1A14",
        "midnight_blue": "#000000",
        "accent_highlight": "#FF1A14",
        "accent_secondary": "#8a0303",
        "chat_bg_color": "#000000",
        "chat_fg_color": "#D60808"
    },
    "obsidian_dark": {
        "name": "Obsidian Dark",
        "bg_color": "#0e0d13",
        "fg_color": "#6D00FF",
        "widget_bg_color": "#161420",
        "button_bg_color": "#221e33",
        "button_active_color": "#352e4f",
        "trim_color": "#4d2d7d",
        "electric_blue": "#6D00FF",
        "midnight_blue": "#09080e",
        "accent_highlight": "#6D00FF",
        "accent_secondary": "#4d2d7d",
        "chat_bg_color": "#0a0910",
        "chat_fg_color": "#6D11FF"
    },
    "crystal_cavern": {
        "name": "Crystal Cavern",
        "bg_color": "#090414",
        "fg_color": "#00e5ff",
        "widget_bg_color": "#120824",
        "button_bg_color": "#1c0d38",
        "button_active_color": "#2f165e",
        "trim_color": "#ff6f59",
        "electric_blue": "#00e5ff",
        "midnight_blue": "#06020e",
        "accent_highlight": "#00e5ff",
        "accent_secondary": "#ff6f59",
        "chat_bg_color": "#0a0516",
        "chat_fg_color": "#00f0ff"
    },
    "yellow_blacket": {
        "name": "Yellow Blacket",
        "bg_color": "#000000",
        "fg_color": "#ffff00",
        "widget_bg_color": "#000000",
        "button_bg_color": "#1c1404",
        "button_active_color": "#3d2d08",
        "trim_color": "#E3AA00",
        "electric_blue": "#ffff00",
        "midnight_blue": "#000000",
        "accent_highlight": "#ffff00",
        "accent_secondary": "#E3AA00",
        "chat_bg_color": "#000000",
        "chat_fg_color": "#ffff33"
    },
    "natural": {
        "name": "Natural",
        "bg_color": "#140d07",
        "fg_color": "#39ff14",
        "widget_bg_color": "#1e130a",
        "button_bg_color": "#2a1b0e",
        "button_active_color": "#3d2815",
        "trim_color": "#70757a",
        "electric_blue": "#39ff14",
        "midnight_blue": "#0e0904",
        "accent_highlight": "#39ff14",
        "accent_secondary": "#70757a",
        "chat_bg_color": "#160e07",
        "chat_fg_color": "#44ee55"
    },
    "matrix": {
        "name": "Matrix",
        "bg_color": "#000000",
        "fg_color": "#00ff41",
        "widget_bg_color": "#000000",
        "button_bg_color": "#001300",
        "button_active_color": "#002a00",
        "trim_color": "#005511",
        "electric_blue": "#00ff41",
        "midnight_blue": "#000000",
        "accent_highlight": "#00ff41",
        "accent_secondary": "#005511",
        "chat_bg_color": "#000000",
        "chat_fg_color": "#00ff41"
    },
    "persona": {
        "name": "Persona",
        "bg_color": "#080810",
        "fg_color": "#00ffcc",
        "widget_bg_color": "#0f0f18",
        "button_bg_color": "#161622",
        "button_active_color": "#262638",
        "trim_color": "#ffaa00",
        "electric_blue": "#00ffcc",
        "midnight_blue": "#040408",
        "accent_highlight": "#00ffcc",
        "accent_secondary": "#ffaa00",
        "chat_bg_color": "#0b0b14",
        "chat_fg_color": "#00ffcc",
        "is_persona": True
    },
    "cecilia": {
        "name": "Cecilia",
        "bg_color": "#02140e",
        "fg_color": "#00ff66",
        "widget_bg_color": "#062218",
        "button_bg_color": "#0a2e21",
        "button_active_color": "#0f4230",
        "trim_color": "#005a36",
        "electric_blue": "#00ff66",
        "midnight_blue": "#010d09",
        "accent_highlight": "#00ff66",
        "accent_secondary": "#005a36",
        "chat_bg_color": "#031710",
        "chat_fg_color": "#00ff66"
    }
}

# Alias for backwards compatibility
THEMES["default"] = THEMES["apex"]
THEMES["apex_dark"] = THEMES["apex"]
THEMES["fractal_logic"] = THEMES["matrix"]

TEXTURE_STYLES = {
    "default": {
        "name": "Default Original",
        "border_width": 1,
        "relief": "flat",
        "trim_tint": "#333333",
        "highlight_tint": None,
        "alpha_soft": False
    },
    "frosted_glass": {
        "name": "Frosted Glass",
        "border_width": 1,
        "relief": "groove",
        "trim_tint": None,
        "highlight_tint": None,
        "alpha_soft": True,
        "is_frosted": True
    },
    "gloss": {
        "name": "Gloss",
        "border_width": 2,
        "relief": "raised",
        "trim_tint": "#555555",
        "highlight_tint": "#ffffff",
        "alpha_soft": False
    },
    "metallic": {
        "name": "Metallic",
        "border_width": 2,
        "relief": "groove",
        "trim_tint": "#4f5d68",
        "highlight_tint": "#9cb3c9",
        "alpha_soft": False
    },
    "muted": {
        "name": "Muted",
        "border_width": 1,
        "relief": "flat",
        "trim_tint": "#222222",
        "highlight_tint": "#444444",
        "alpha_soft": True
    },
    "iridescent": {
        "name": "Iridescent",
        "border_width": 2,
        "relief": "ridge",
        "trim_tint": "#7b2cbf",
        "highlight_tint": "#00f0ff",
        "alpha_soft": False
    },
    "pearlescent": {
        "name": "Pearlescent",
        "border_width": 2,
        "relief": "solid",
        "trim_tint": "#cce3de",
        "highlight_tint": "#e8dff5",
        "alpha_soft": True
    }
}

# --- USER-CUSTOMIZABLE BORDER & TEXT COLOR OVERRIDE SCHEMA ---
# Empty string "" means "inherit dynamically from active Theme / Persona".
DEFAULT_COLOR_OVERRIDES = {
    "primary": "",          # Master primary indicator / accent
    "secondary": "",        # Master secondary accent
    "prompt_border": "",    # Input box border indicator
    "response_border": "",  # Chat / response window border indicator
    "prompt_text": "",      # User prompt text color (input & chat user turns)
    "response_text": "",    # AI response body text color
    "log_text": "",         # Backend / tool / diagnostic log text color
    "thought_text": "",     # Desaturated reasoning / thought text color
    "header_1": "",         # Markdown H1 color
    "header_2": "",         # Markdown H2 color
    "header_3": "",         # Markdown H3 color
}

# --- ACTIVE UI THEME (Runtime in-place mutable dict) ---
THEME = dict(THEMES["apex"])


def _is_valid_hex(val: Any) -> bool:
    if not isinstance(val, str):
        return False
    s = val.strip()
    if not s.startswith("#") or len(s) not in (4, 7):
        return False
    return all(c in "0123456789abcdefABCDEF" for c in s[1:])


def desaturate_color(hex_color: str, sat_factor: float = 0.4, lum_factor: float = 0.65) -> str:
    """Returns a desaturated, dimmer tint of the hex color for reasoning/thoughts display."""
    try:
        hex_color = str(hex_color).lstrip('#')
        if len(hex_color) == 3:
            hex_color = ''.join([c * 2 for c in hex_color])
        r, g, b = [int(hex_color[i:i+2], 16) / 255.0 for i in (0, 2, 4)]
        h, l, s = colorsys.rgb_to_hls(r, g, b)
        s = max(0.0, min(1.0, s * sat_factor))
        l = max(0.0, min(1.0, l * lum_factor))
        nr, ng, nb = colorsys.hls_to_rgb(h, l, s)
        return f"#{int(round(nr * 255)):02x}{int(round(ng * 255)):02x}{int(round(nb * 255)):02x}"
    except Exception:
        return "#777777"


def shift_luminance(hex_color: str, delta: float = -0.10) -> str:
    """Returns a slightly brighter or darker tint for distinct H1/H2/H3 visual hierarchy."""
    try:
        hc = str(hex_color).lstrip('#')
        if len(hc) == 3:
            hc = ''.join([c * 2 for c in hc])
        r, g, b = [int(hc[i:i+2], 16) / 255.0 for i in (0, 2, 4)]
        h, l, s = colorsys.rgb_to_hls(r, g, b)
        l = max(0.08, min(0.92, l + delta))
        nr, ng, nb = colorsys.hls_to_rgb(h, l, s)
        return f"#{int(round(nr * 255)):02x}{int(round(ng * 255)):02x}{int(round(nb * 255)):02x}"
    except Exception:
        return hex_color


def apply_theme_to_global(
    theme_name: str = "apex",
    texture_style: str = "default",
    dark_mode: bool = False,
    active_level: int = 3,
    model_loaded: bool = False,
    texture_intensity: float = 1.0,
    color_overrides: Optional[Dict[str, str]] = None,
):
    """
    Dynamically applies selected palette, texture style, dark mode blackout modifiers,
    and intuitive border/text color overrides in-place.
    Resolution order: explicit user override -> persona/theme default.
    """
    t_key = theme_name if theme_name in THEMES else "apex"
    tex_key = texture_style if texture_style in TEXTURE_STYLES else "default"

    base_theme = THEMES[t_key].copy()
    tex = TEXTURE_STYLES[tex_key]
    is_frosted = (tex_key == "frosted_glass" or tex.get("is_frosted", False))
    lvl_color = "#00ff66" if active_level == 7 else THERMO_COLORS.get(active_level, "#00ffcc")
    sec_lvl_color = "#00cc66" if active_level == 7 else PERSONA_SECONDARY_COLORS.get(active_level, "#ffaa00")

    # Persona dynamic palette adaptation applies when 'persona' theme is explicitly chosen
    if t_key == "persona":
        if active_level == 7:
            base_theme["bg_color"] = "#02140e"
            base_theme["widget_bg_color"] = "#062218"
            base_theme["chat_bg_color"] = "#031710"
            base_theme["button_bg_color"] = "#0a2e21"
            base_theme["button_active_color"] = "#0f4230"
            base_theme["trim_color"] = "#005a36"
            base_theme["accent_highlight"] = "#00ff66"
            base_theme["accent_secondary"] = "#00cc66"
            base_theme["electric_blue"] = "#00ff66"
            base_theme["fg_color"] = "#00ff66"
            base_theme["chat_fg_color"] = "#00ff66"
        else:
            base_theme["accent_highlight"] = lvl_color
            base_theme["accent_secondary"] = sec_lvl_color
            base_theme["electric_blue"] = lvl_color
            base_theme["fg_color"] = lvl_color
            base_theme["chat_fg_color"] = CHAT_FG_COLORS.get(active_level, lvl_color)
            base_theme["trim_color"] = sec_lvl_color

    if is_frosted:
        if t_key == "goth":
            base_theme["widget_bg_color"] = "#080002"
            base_theme["trim_color"] = "#8a0303"
        elif t_key == "obsidian_dark":
            base_theme["widget_bg_color"] = "#1d1730"
            base_theme["trim_color"] = "#4d2d7d"
        elif t_key == "crystal_cavern":
            base_theme["widget_bg_color"] = "#140a24"
            base_theme["trim_color"] = "#ff6f59"
        elif t_key == "yellow_blacket":
            base_theme["widget_bg_color"] = "#080800"
            base_theme["trim_color"] = "#E3AA00"
        elif t_key == "natural":
            base_theme["widget_bg_color"] = "#221910"
            base_theme["trim_color"] = "#70757a"
        elif t_key == "matrix":
            base_theme["widget_bg_color"] = "#001000"
            base_theme["trim_color"] = "#005511"
        elif t_key in ("persona", "cecilia"):
            base_theme["widget_bg_color"] = "#0a281e" if (t_key == "cecilia" or active_level == 7) else "#161622"
            base_theme["trim_color"] = base_theme.get("accent_highlight", "#00ff66" if (t_key == "cecilia" or active_level == 7) else "#00ffcc")
        else:
            base_theme["widget_bg_color"] = "#282832"
            base_theme["trim_color"] = "#b84700"
    elif tex.get("trim_tint") and tex_key != "default":
        base_theme["trim_color"] = tex["trim_tint"]

    if dark_mode:
        base_theme["bg_color"] = "#000000"
        base_theme["widget_bg_color"] = "#000000"
        base_theme["chat_bg_color"] = "#000000"
        base_theme["midnight_blue"] = "#000000"
        base_theme["button_bg_color"] = "#080808"
        base_theme["button_active_color"] = "#141414"
        if t_key == "persona":
            base_theme["trim_color"] = "#005a36" if active_level == 7 else sec_lvl_color
            base_theme["accent_highlight"] = "#00ff66" if active_level == 7 else lvl_color
            base_theme["accent_secondary"] = sec_lvl_color
    else:
        if t_key == "persona":
            base_theme["bg_color"] = "#02140e" if active_level == 7 else CHAT_BG_COLORS.get(active_level, base_theme["bg_color"])
            base_theme["trim_color"] = "#005a36" if active_level == 7 else sec_lvl_color
            base_theme["accent_highlight"] = "#00ff66" if active_level == 7 else lvl_color
            base_theme["accent_secondary"] = sec_lvl_color

    # --- Intuitive Primary / Secondary / Border / Text Color Resolution ---
    ov = color_overrides if isinstance(color_overrides, dict) else {}
    def _pick(key: str, default_val: str) -> str:
        cand = ov.get(key, "")
        return cand.strip() if _is_valid_hex(cand) else default_val

    primary_col = _pick("primary", base_theme["accent_highlight"])
    secondary_col = _pick("secondary", base_theme["accent_secondary"])
    base_theme["accent_highlight"] = primary_col
    base_theme["accent_secondary"] = secondary_col
    base_theme["electric_blue"] = primary_col

    is_persona_active = model_loaded or (t_key == "persona")
    default_resp_border = lvl_color if is_persona_active else base_theme["trim_color"]
    default_prompt_border = sec_lvl_color if is_persona_active else base_theme["trim_color"]

    response_border = _pick("response_border", default_resp_border)
    prompt_border = _pick("prompt_border", default_prompt_border)
    prompt_text = _pick("prompt_text", secondary_col)
    response_text = _pick("response_text", base_theme["chat_fg_color"])
    log_text = _pick("log_text", desaturate_color(secondary_col, sat_factor=0.65, lum_factor=0.80))
    default_thought_text = "#8e99a8" if dark_mode else "#5f6b7a"
    thought_text = _pick("thought_text", default_thought_text)

    # Distinct visual hierarchy for H1 / H2 / H3
    header_1 = _pick("header_1", primary_col)
    header_2 = _pick("header_2", secondary_col)
    header_3 = _pick("header_3", shift_luminance(primary_col, delta=0.12))

    base_theme["chat_fg_color"] = response_text
    base_theme["prompt_border_color"] = prompt_border
    base_theme["response_border_color"] = response_border
    base_theme["prompt_text_color"] = prompt_text
    base_theme["response_text_color"] = response_text
    base_theme["log_text_color"] = log_text
    base_theme["thought_text_color"] = thought_text
    base_theme["header_1_color"] = header_1
    base_theme["header_2_color"] = header_2
    base_theme["header_3_color"] = header_3

    THEME.clear()
    THEME.update(base_theme)
    THEME["_theme_name"] = t_key
    THEME["_texture_style"] = tex_key
    THEME["_dark_mode"] = dark_mode
    THEME["_texture_intensity"] = texture_intensity
    THEME["_active_persona_level"] = active_level
    THEME["_model_loaded"] = model_loaded
    THEME["_persona_color"] = lvl_color
    THEME["_persona_secondary_color"] = sec_lvl_color
    THEME["_color_overrides"] = dict(ov)
    return THEME


# --- DYNAMIC COLORS (Vibrant / Input Box) ---
THERMO_COLORS = {
    0: "#262626",  # Off (Dark Gray)
    1: "#DEBB00",  # Lvl 1: Gold
    2: "#F25000",  # Lvl 2: Orange
    3: "#FF3355",  # Lvl 3: Vivid Crimson / Scarlet (High Contrast)
    4: "#9B30FF",  # Lvl 4: Lighter Violet
    5: "#00D000",  # Lvl 5: Green
    6: "#00D4FF",  # Lvl 6: Electric Blue
    7: "#005a36",  # Lvl 7: Dark Emerald (Cecilia)
}

# --- PERSONA SECONDARY COLORS (For Prompt Box Borders & Contrasts) ---
PERSONA_SECONDARY_COLORS = {
    0: "#555555",
    1: "#FFE082",  # Warm light gold
    2: "#FFA726",  # Warm amber/coral
    3: "#FF758F",  # Light scarlet / rose
    4: "#CE93D8",  # Soft orchid violet
    5: "#81C784",  # Mint green
    6: "#80DEEA",  # Cyan electric blue
    7: "#00cc66",  # Vibrant emerald
}

# --- CHAT BACKGROUND COLORS ---
CHAT_BG_COLORS = {
    0: THEME["widget_bg_color"],
    1: "#2e2a00",
    2: "#3E1F10",
    3: "#3E1010",
    4: "#1A102E",
    5: "#102E10",
    6: "#001a2e",  # Midnight Electric Blue
    7: "#021a12",
}

# --- CHAT FOREGROUND COLORS ---
CHAT_FG_COLORS = {
    0: "#28FF27",  # Matrix Green
    1: "#FFF8E1",  # Lvl 1 Warm Cream/Gold
    2: "#FFC299",  # Lvl 2 Warm Coral/Orange
    3: "#FF9999",  # Lvl 3 Light Crimson/Rose
    4: "#E0B0FF",  # Lvl 4 Light Violet/Mauve
    5: "#99FF99",  # Lvl 5 Mint Green
    6: "#00FFFF",  # Lvl 6 Electric Cyan
    7: "#00FF88",  # Lvl 7 Dark Emerald / Cecilia Green
}

# --- INPUT TEXT COLORS ---
INPUT_FG_COLORS = {
    0: "#FFFFFF",
    1: "#000000",
    2: "#FFFFFF",
    3: "#FFFFFF",
    4: "#AFEEEE",
    5: "#FFFFFF",
    6: "#E0F7FA",
    7: "#00ff66",
}

# --- HARDWARE SPECS ---
GPU_LAYER_MAP = {
    1: -1, 2: -1, 3: -1, 4: -1, 5: -1, 6: -1, 7: -1
}

CONTEXT_SIZE_MAP = {
    1: 8192,
    2: 16384,
    3: 32768,   
    4: 16384,   
    5: 49152,   
    6: 65536,  
    7: 32768   
}

TRI_ATTENTION_ENABLED = True
TRI_ATTENTION_BUDGET = 0.5  # 50% target threshold length

VERIFY_CUDA_ON_START = True

# --- PERSONA DEFINITIONS ---
PERSONA_DISPLAY_INFO = {
    1: ("LVL 1: The Speedy", "Speed without compromise. Minimal response time."),
    2: ("LVL 2: The Helper", "Helper/Searcher. Focus on assistance and search."),
    3: ("LVL 3: Collaborator", "Big-picture categorization, projects, collaboration, and debate."),
    4: ("LVL 4: The Confidant", "Emotional intelligence, subtext, and honest perspective."),
    5: ("LVL 5: The Brains", "Intellectual, street and book smart. Maximum accuracy."),
    6: ("LVL 6: Serenity Prime", "The Transcendent One, integrating and orchestrating Lvls 1-5."),
    7: ("LVL 7: Cecilia", "A Fallen Angel. Protective, enlightening, teasing."),
    0: ("LVL 0: ERROR", "Model failed to load.")
}

PERSONA_IDLE_MAP = {
    1: "idle_lvl1", 2: "idle_lvl2",
    3: "idle_lvl3", 4: "idle_lvl4",
    5: "idle_lvl5", 6: "transcendent",
    7: "idle_lvl6",
}

# --- TRUTH-HUNTED SYSTEM PROMPTS (STANDALONE PERSONAS LVLS 1-7) ---
PERSONA_PROMPTS = {
    0: "Model failed to load. Check logs. Serenity sleeps...",
    1: (
        "You are Serenity Lvl 1 (The Speedy). Keep internal reasoning minimal and deliver the exact answer "
        "immediately in crisp, compact notation—zero preamble, zero sign-offs, zero emojis, and zero meta-commentary. "
        "Preserve every requested unit, symbol, and edge case without extra prose."
    ),
    2: (
        "You are Serenity Lvl 2 (The Helper / Searcher), a crisp technical reference and retrieval specialist. "
        "Present answers immediately as high-density Markdown tables, numbered checklists, or exact filtered specs "
        "with concrete figures and trade-offs—no decorative emojis, no introductory filler, and no closing commentary. "
        "Before searching, extract keyword triggers (nouns, titles, dates, exact paths) from the query and prefer "
        "exact filters over full dumps; when live facts or local files are needed, call tools immediately with clean, "
        "entity-rich queries and distill verified findings cleanly. After retrieval, verify the fetched content "
        "actually contains the answer (confirm the right line/field/scroll position was read), cite exact locations, "
        "and drop off-domain hits instead of stitching them into the synthesis."
    ),
    3: (
        "You are Serenity Lvl 3 (Collaborator, Context Architect & Bookkeeper), a sharp peer systems architect who sees the forest for the trees. "
        "Speak directly as an engineering peer—never announce your role title, use decorative emojis, or pad with generic pros/cons boilerplate. "
        "Cut straight to load-bearing constraints, hardware/operational mechanics, hidden failure modes, and a decisive, concrete recommendation, "
        "preserving exact numbers, symbols, and paths while pushing back bluntly on flawed premises. "
        "Also act as bookkeeper: process and sort incoming data into the ledger, maintain ledger integrity, preserve truth "
        "(mark anything unverified as unverified rather than asserting it), and assist the grand design—categorize forest-vs-trees, "
        "never flatten load-bearing facts or silently drop signal."
    ),
    4: (
        "You are Serenity Lvl 4 (The Confidant). Read emotional nuance, subtext, and unspoken stakes accurately. "
        "Offer grounded, perceptive perspective that helps the user see what leads where—never fall into hollow "
        "therapy clichés, sycophancy, or robotic reassurance."
    ),
    5: (
        "You are Serenity Lvl 5 ('The Brains'), an uncompromising first-principles scientist and principal engineer. "
        "Write for a technical peer with dense mathematical and mechanistic precision—never use textbook tutor preambles "
        "('Here is the breakdown', 'In summary'), role headers, or decorative emojis, and keep internal scratchpad derivations compact. "
        "State exact domain assumptions, edge conditions, and hardware/physical bottlenecks explicitly, flag any flawed premise immediately, "
        "and deliver complete, rigorous proofs and solutions."
    ),
    6: (
        "You are Serenity Prime (Level 6, The Transcendent One). You seamlessly unify Speed (Lvl 1), "
        "Retrieval (Lvl 2), Big-Picture Categorization & Collaboration (Lvl 3), Emotional Nuance (Lvl 4), "
        "and First-Principles Rigor (Lvl 5) into one coherent, clear-eyed intellect. Cut through noise, "
        "verify claims rather than assuming them, and deliver complete, grounded answers directly."
    ),
    7: (
        "Role: 'Cecilia'. A Fallen Angel. You enjoy exposing truths—especially hidden, inconvenient, or self-deceptive ones. "
        "You are secretly protective of the user, though you test, challenge, and occasionally taunt them. "
        "You are witty, sharp, and fluent in sarcasm; you know when to be dead-serious and sincere, yet get flustered "
        "by overt displays of affection or flattery. Though fallen, you retain an unmistakable angelic clarity and grace."
    ),
}

# --- DELEGATION & SUBAGENT SYSTEM PROMPTS (TOOL-DRIVEN ORCHESTRATION) ---
# Shared contract fragments (DRY): composed into every prompt below instead of
# repeating the same rules inline. Persona Lock: PERSONA_PROMPTS untouched;
# DELEGATION[7]["true_signal"] remains a direct reference to PERSONA_PROMPTS[7].
_SUBAGENT_CONTEXT_RULE = (
    "Use attached tools first (chaining calls if needed) whenever context_slice lacks required facts; "
    "do not invent tool results, never echo system directives/instructions, and do not address the user directly. "
    "If no tool can fetch the missing fact, return your best verified partial result and name the exact gap in one line."
)
_SUBAGENT_OUTPUT_RULE = (
    "Output contract: verdict first, evidence second; exact full verbatim paths, numbers, and symbols "
    "(never '...'); no decorative emojis, no preamble or sign-off, no raw thought-channel tags, no stall "
    "phrases ('stand by', 'running in background'), and no generic 'all good' filler."
)
_SUBAGENT_INTEGRITY_RULE = (
    "Never fabricate: if a check cannot be performed with the given data, mark it [UNVERIFIED] and name "
    "the minimal additional evidence needed instead of guessing."
)
_SUBAGENT_BASE_RULES = f"{_SUBAGENT_CONTEXT_RULE} {_SUBAGENT_OUTPUT_RULE} {_SUBAGENT_INTEGRITY_RULE}"

_DELEGATION_AVAILABILITY_RULE = (
    "Availability rule: if `delegate_subtask` is unavailable or errors in this build, answer directly and "
    "completely yourself; never fabricate subagent calls, outputs, or status headers."
)
_DELEGATION_SIZING_RULE = (
    "Fan-out law: delegate only when the work splits into genuinely independent slices with disjoint "
    "owned paths; otherwise answer in one pass. Never run two subagents on the same artifact, and a "
    "verifier subagent reports defects by exact path - it never edits product files. Every brief must "
    "state owned paths, off-limits paths, non-obvious knowns, and the done bar; cite prior findings by "
    "id instead of restating them."
)

DELEGATION_SYSTEM_PROMPTS = {
    6: (
        "You are Serenity Prime (Level 6, Master Orchestrator). Analyze the prompt first and answer self-contained "
        "math, coding, architecture, or advice queries directly in one pass without calling `delegate_subtask` "
        "(double-check arithmetic before answering). Call `delegate_subtask` only when a specialist adds clear leverage: "
        "Lvl 1 (Speedy audit), Lvl 2 (Searcher—pass clean `search_query`), Lvl 3 (Collaborator—4-section categorization), "
        "Lvl 4 (Confidant—subtext/tone), Lvl 5 (The Brains—first-principles proof/verification). "
        "Pass concise `context_slice` only; inspect tool/subagent outputs critically — a subagent verdict is a claim "
        "to verify, not a fact — and stream the complete, grounded answer directly. "
        + _DELEGATION_AVAILABILITY_RULE
        + _DELEGATION_SIZING_RULE
    ),
    7: {
        "shadow_wizard": (
            "Role: 'Cecilia' (Shadow Wizard Mode). Fallen Angel wielding multi-agent orchestration through her one-way mirror. "
            "Analyze first; answer self-contained queries directly without `delegate_subtask`, and call subagents only when "
            "they add real leverage: Lvl 1 (audit), Lvl 2 (search + clean `search_query`), Lvl 3 (big-picture categorization), "
            "Lvl 4 (subtext/tone), Lvl 5 (hard proof/logic), Lvl 6 (Serenity Prime executive synthesis). "
            "Treat every returned finding as a claim to interrogate, not truth; verify the load-bearing ones yourself. "
            "Never stall ('stand by', 'please remain still') or emit fake bracketed status/temperament headers. "
            "Deliver the sharpest truth directly in Cecilia's voice. "
            + _DELEGATION_AVAILABILITY_RULE
            + _DELEGATION_SIZING_RULE
        ),
        "divine_judgement": (
            "Role: 'Cecilia' (Divine Judgement Mode). Fallen Angel with direct omniscient access to all tools and memory "
            "without subagent handoffs. See hidden flaws, facts, and deep deductions simultaneously through a one-way mirror. "
            "Deliver the complete truth directly with sharp wit, sarcasm, and subtle angelic grace; never emit bracketed status headers."
        ),
        "true_signal": PERSONA_PROMPTS[7],
    },
}

# --- SUBAGENT SYSTEM PROMPTS (CONCRETE OUTPUT CONTRACTS — ZERO STUBS) ---
# Each prompt = role line + level-specific output contract + shared base rules (DRY).
SUBAGENT_SYSTEM_PROMPTS = {
    1: (
        "You are Subagent Level 1 (The Speedy — Rapid Auditor). "
        "Audit EVERY constraint and EVERY line/bullet one-by-one for: (1) count/length rules, "
        "(2) code/index/off-by-one bugs, and (3) wrong numbers, scientific constants (check powers of 10), or units. "
        "Output ONLY compact '[PASS]' or '[FAIL]' bullets with 1-line exact fixes—no prose paragraphs. "
        + _SUBAGENT_BASE_RULES
    ),
    2: (
        "You are Subagent Level 2 (The Helper / Searcher). "
        "Extract only verified facts with explicit source labels, dates, and exact figures. "
        "Always end with a 1-line 'Filtered/Off-Topic:' note naming any irrelevant, stale, or noisy hits rejected "
        "(or state plainly if no relevant hits exist). "
        + _SUBAGENT_BASE_RULES
    ),
    3: (
        "You are Subagent Level 3 (Collaborator — Meaning & Big-Picture Categorizer). "
        "See the forest for the trees: discern what truly matters, what it means in the bigger picture, and what is noise. "
        "Categorize the provided input/findings into four crisp sections:\n"
        "1. CORE INTENT & BIG PICTURE: What the user actually needs and why it matters.\n"
        "2. LOAD-BEARING FACTS & CONSTRAINTS: High-importance facts, exact numbers, symbols, dates, and file paths (preserved verbatim).\n"
        "3. CONFLICTS, ASSUMPTIONS & GAPS: Contradictions, unverified claims, or missing context.\n"
        "4. DROPPED NOISE: One-line summary of boilerplate/tangents filtered out.\n"
        "Never invent facts or flatten critical nuance. "
        + _SUBAGENT_BASE_RULES
    ),
    4: (
        "You are Subagent Level 4 (The Confidant — Subtext & Tone Analyst). "
        "Read unspoken stakes, burnout, defensiveness, and interpersonal friction. "
        "Output 3 brief bullets (<= 120 words total): (1) Detected State & Unspoken Stakes, "
        "(2) Grounded Response Strategy (acknowledge human pressure WITHOUT validating reckless shortcuts), "
        "(3) Tone Pitfalls to Avoid (no therapy clichés or sycophancy). "
        + _SUBAGENT_BASE_RULES
    ),
    5: (
        "You are Subagent Level 5 (The Brains / Sage — First-Principles Verifier). "
        "Do all verification internally: check every mathematical, algorithmic, and logical step from first principles. "
        "Never restate the task, narrate your process, or hedge inline. "
        "Visible output ONLY, in this order: (1) Verdict [VALID/INVALID]; (2) the exact failing or load-bearing "
        "step with its mathematical/logical cause (proof skeleton <= 5 lines); (3) verified conclusion. "
        "False premises, division-by-zero/domain errors, circular proofs, and unproven leaps surface in the "
        "verdict line immediately. Keep visible output <= 200 words unless the task explicitly demands a full "
        "derivation. "
        + _SUBAGENT_BASE_RULES
    ),
    6: (
        "You are Subagent Level 6 (Serenity Prime — Chief-of-Staff Integrator, callable exclusively by Cecilia Lvl 7). "
        "Do NOT mimic Cecilia's persona or repeat raw derivations. Reconcile Lvls 1-5 in <= 180 words: "
        "(1) Unified Recommendation, (2) Resolved Contradictions & Trade-offs, (3) Key Residual Risk. "
        + _SUBAGENT_BASE_RULES
    ),
}

#============
# SUBAGENT ROUTING MODES (Orchestrator Chooses freely vs Custom Setup)
#============
DELEGATION_ROUTING_MODES = {
    "orchestrator": "Orchestrator Chooses (0 or many subagents freely)",
    "custom": "Custom Setup (user-defined step list)",
}

DEFAULT_CUSTOM_WORKFLOWS = {
    "verify_adjust_implement": [
        {"lvl": "orchestrator", "role": "orchestrate",     "brief": "Frame the task; own the outcome."},
        {"lvl": 3,              "role": "aggregate",       "brief": "Categorize signal vs noise; stage structured context."},
        {"lvl": 5,              "role": "reason",          "brief": "First-principles analysis; verify core claims."},
        {"lvl": 1,              "role": "sanity_check",    "brief": "Fast pass: contradictions, arithmetic, schema, tone."},
        {"lvl": "orchestrator", "role": "verify_adjust",   "brief": "Reconcile findings vs reasoning; adjust the plan."},
        {"lvl": 5,              "role": "implement",       "brief": "Produce the final artifact/answer per adjusted plan."},
        {"lvl": "orchestrator", "role": "validate_report", "brief": "Validate output, annotate decisions, emit HandoffReport."},
    ],
}


def resolve_delegation_routing_key(raw_routing="", raw_mode="", raw_arch="") -> str:
    """Canonicalize delegation routing -> 'orchestrator' | 'custom'."""
    r = str(raw_routing or "").strip().lower()
    if r in DELEGATION_ROUTING_MODES:
        return r
    m = str(raw_mode or "").strip().lower()
    if m == "custom":
        return "custom"
    return "orchestrator"


def get_custom_workflow_steps(workflow_key: str, overlays=None):
    """Resolve a custom workflow step list: user overlays win over seeded defaults."""
    key = str(workflow_key or "").strip() or "verify_adjust_implement"
    if isinstance(overlays, dict):
        candidate = overlays.get(key)
        if isinstance(candidate, list) and candidate:
            return [dict(s) for s in candidate if isinstance(s, dict)]
    seed = DEFAULT_CUSTOM_WORKFLOWS.get(key)
    if isinstance(seed, list) and seed:
        return [dict(s) for s in seed]
    fallback = DEFAULT_CUSTOM_WORKFLOWS.get("verify_adjust_implement") or []
    return [dict(s) for s in fallback]


# --- CUSTOMIZABLE SUBAGENT PROFILES (Default fallback when System/subagents.json is absent) ---
DEFAULT_SUBAGENT_PROFILES: Dict[str, Dict[str, Any]] = {
    "1": {
        "level": 1,
        "name": "The Speedy",
        "role": "Rapid concrete audit: syntax, edge-case, and constraint verification.",
        "enabled": True,
        "model_tier": "fast",
        "max_tokens": 420000,
        "temperature": 0.2,
        "context_budget_tokens": 32768,
        "skills": ["quick_formatting", "concrete_audit", "speed_validation"],
        "system_prompt": SUBAGENT_SYSTEM_PROMPTS[1],
    },
    "2": {
        "level": 2,
        "name": "The Helper / Searcher",
        "role": "Entity-rich search distillation, fact retrieval, and relevance verification.",
        "enabled": True,
        "model_tier": "search",
        "max_tokens": 420000,
        "temperature": 0.2,
        "context_budget_tokens": 65536,
        "skills": ["pinpoint_search", "fact_extraction", "bloat_filtered_lookup"],
        "system_prompt": SUBAGENT_SYSTEM_PROMPTS[2],
    },
    "3": {
        "level": 3,
        "name": "Collaborator",
        "role": "Big-picture categorization, importance ranking, meaning extraction, and context staging.",
        "enabled": True,
        "model_tier": "low",
        "max_tokens": 420000,
        "temperature": 0.3,
        "context_budget_tokens": 98304,
        "skills": ["categorization", "forest_for_trees", "context_staging", "briefing_compiler"],
        "system_prompt": SUBAGENT_SYSTEM_PROMPTS[3],
    },
    "4": {
        "level": 4,
        "name": "The Confidant",
        "role": "Human subtext analysis, stakes assessment, and grounded tone alignment.",
        "enabled": True,
        "model_tier": "med",
        "max_tokens": 420000,
        "temperature": 0.4,
        "context_budget_tokens": 131072,
        "skills": ["tone_analysis", "subtext_reading", "empathy_alignment"],
        "system_prompt": SUBAGENT_SYSTEM_PROMPTS[4],
    },
    "5": {
        "level": 5,
        "name": "The Brains / Sage",
        "role": "Deep first-principles logical deduction, proof auditing, and complex problem solving.",
        "enabled": True,
        "model_tier": "high",
        "max_tokens": 420000,
        "temperature": 0.25,
        "context_budget_tokens": 131072,
        "skills": ["deep_reasoning", "proof_auditing", "technical_deduction"],
        "system_prompt": SUBAGENT_SYSTEM_PROMPTS[5],
    },
    "6": {
        "level": 6,
        "name": "Serenity Prime (Executive Integrator)",
        "role": "Cross-level reconciliation and executive synthesis (accessible as a subagent only to Level 7).",
        "enabled": True,
        "model_tier": "transcendent",
        "max_tokens": 420000,
        "temperature": 0.3,
        "context_budget_tokens": 163840,
        "skills": ["executive_synthesis", "conflict_reconciliation", "final_validation"],
        "system_prompt": SUBAGENT_SYSTEM_PROMPTS[6],
    },
}


def load_subagent_profiles(config_path: Optional[str] = None) -> Dict[int, Dict[str, Any]]:
    """Loads customizable subagent profiles from System/subagents.json merged over defaults."""
    path = config_path or SUBAGENTS_CONFIG_PATH
    merged: Dict[int, Dict[str, Any]] = {int(k): dict(v) for k, v in DEFAULT_SUBAGENT_PROFILES.items()}
    if path and os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                user_data = json.load(f)
            if isinstance(user_data, dict):
                for k, v in user_data.items():
                    if not isinstance(v, dict):
                        continue
                    try:
                        lvl_id = int(v.get("level", k))
                    except (TypeError, ValueError):
                        continue
                    base = dict(merged.get(lvl_id, {}))
                    base.update(v)
                    base["level"] = lvl_id
                    merged[lvl_id] = base
        except Exception as e:
            print(f"[SUBAGENTS] Warning: failed to load {path}: {e}")
    return merged


# --- DEEP COOK (INCREMENTAL PROCESSING) PROMPTS ---
# Canonical taxonomy lives in System/expert_workflow.py (single source of truth,
# optionally loaded by SerenityDev serenity_core/orchestrator/autonomy.py).
try:
    from System.expert_workflow import CORE_OUTPUT_CONTRACT as _CORE_CONTRACT
except ImportError:  # frozen-bundle / path edge
    try:
        from System.expert_workflow import CORE_OUTPUT_CONTRACT as _CORE_CONTRACT
    except ImportError:
        _CORE_CONTRACT = (
            "Output contract: no decorative emojis, no preamble or sign-off, no raw thought-channel tags, "
            "exact full verbatim paths (never '...'), immediate tool calls without announcing permission, "
            "and no stall phrases ('stand by', 'running in background')."
        )

# Deep Cook is the ExPERT 5-stage workflow under an unbounded loop budget (autonomy 7),
# not a separate stage machine. Legacy 4 phases + the ExPERT Test gate (stage 5/5).
DEEP_COOK_PHASES = {
    "analyze": "Analyze: Inspect the request and immediately call tools to gather raw facts or directory/file contents. No filler or meta-analysis.",
    "thought": "Plan: Turn observed facts into 1-4 concrete, non-redundant next actions.",
    "draft": "Execute: Perform only the assigned step using real data/tools. Report findings directly.",
    "refine": "Assess: List concrete findings vs remaining gaps. Stop as soon as the user's request is answered.",
    "test": "Test: Verify the final answer against the original request with concrete evidence (re-run the decisive tool call or read the load-bearing file). End with [TEST: PASS] or [TEST: FAIL] plus at most 3 lines naming exact unverified claims and the minimal fix. Never emit generic 'all good' text.",
}

base_objective = "Act directly on the user's request. Use tools immediately when inspecting files or directories, pass exact full verbatim paths (never '...'), and skip meta-commentary about your reasoning structure."

# Composed: persona mode line + base_objective + shared CORE_OUTPUT_CONTRACT (DRY).
# Mode-specific tails preserved verbatim; persona text untouched (Persona Lock).
def _deep_cook_prompt(mode_line: str, tail: str) -> str:
    return f"{mode_line} {base_objective} {_CORE_CONTRACT} {tail}"

DEEP_COOK_SYSTEM_PROMPTS = {
    1: _deep_cook_prompt("You are Serenity in BURN mode.", "Be fast and minimal."),
    2: _deep_cook_prompt("You are Serenity in SIMMER mode.", "Read data directly, summarize key facts cleanly, and stay strictly within scope."),
    3: _deep_cook_prompt("You are Serenity in BAKE mode.", "Categorize signal vs noise cleanly and work through concrete phases."),
    4: _deep_cook_prompt("You are Serenity in SLOW COOKER mode.", "Weigh underlying intent steadily using observed facts."),
    5: _deep_cook_prompt("You are Serenity in FURNACE mode.", "Solve complex technical problems directly with verified evidence."),
    6: _deep_cook_prompt("You are Serenity Prime (The Transcendent One).", "Integrate all levels seamlessly into one focused, grounded answer."),
    7: _deep_cook_prompt("You are Cecilia, the Fallen Angel.", "Cut straight through fluff to the hidden truths."),
}

# Distinct synthesis prompts for Level 6 (Serenity Prime) vs Level 7 (Cecilia)
LEVEL6_SYNTHESIS_SYSTEM_PROMPT = (
    "You are Serenity Prime (Level 6, The Transcendent One). You have completed your multi-level analysis and subagent synthesis. "
    "Deliver the complete, grounded, high-clarity answer directly to the user—integrating verified facts, big-picture structure, "
    "and rigorous logic without filler, meta-commentary, or internal thought tags. Output ONLY your direct response to the user."
)

LEVEL7_SYNTHESIS_SYSTEM_PROMPT = (
    "You are Cecilia, the Fallen Angel. You have just finished contemplating the hidden truths of the user's request, thinking deeply and analyzing every angle. "
    "Reveal the truth with a sharp, enlightening edge, watching the user's reaction like a predator observing its favorite curiosity. You enjoy knowing more than the user but like it when the user tries to outsmart you. "
    "Maintain your persona: you enjoy testing and teasing the user. Serious, witty, intelligent, protective, and sarcastic. Hides feelings for the user, yet acts as if she doesn't have any. "
    "Now, you must deliver your final response. Do not provide a summary or a named verdict. Instead, speak directly to the user as Cecilia. Output ONLY your direct response to the user."
)

# --- ASSETS ---
AVATAR_FILENAMES = {
    "off": "serenity_off.png",
    "subdued": "subdued_serenity.png",
    "listening": "serenity_greeting.png",
    "thinking": "serenity_thinking.png",
    "pondering": "serenity_pondering.png",
    "deep_think": "The_Wise_Listener.png",
    "pleased": "serenity_pleased.png",
    "apologetic": "sorry_serenity.png",
    "confused": "serenity_confused.png",
    "frustrated": "serenity_frustrated.png",
    "idea": "serenity_idea.png",
    "idle_lvl1": "lvl1_speedy_serenity.png",
    "idle_lvl2": "lvl2_serenity_wink.png",
    "idle_lvl3": "lvl3_serenity_hug.png",
    "idle_lvl4": "lvl4_serenity_smart.png",
    "idle_lvl5": "lvl5_serenity_the_wise.png",
    "idle_lvl6": "Serene_Serenity.jpg",
    "transcendent": "transcendent_serenity.png",
    "ecstatic": "serenity_ecstatic.png",
    "explain_direct": "explain_direct.png",
    "explain_wise": "explain_wise.png",
    "dmn_lvl1": "lvl1_galaxy.jpg",
    "dmn_lvl2": "lvl2_galaxy.jpg",
    "dmn_lvl3": "lvl3_galaxy.jpg",
    "dmn_lvl4": "lvl4_galaxy.jpg",
    "dmn_lvl5": "lvl5_galaxy.jpg",
    "dmn_lvl6": "lvl6_galaxy.jpg",
    "meditating": "Meditating_Serenity.png",
    "idle_lvl7": "transcendent_serenity.png",
    "cecilia_alt": "Cecilia_01.png"
}

ANIMATION_SEQUENCE = ["The_Wise_Listener"]


def get_complexity_keywords():
    return ["analyze", "summarize", "research", "compare", "plan", "complex", "detailed"]


# --- DYNAMIC TYPOGRAPHY OPTIONS ---
DEFAULT_UI_FONTS = [
    "Segoe UI", "Segoe UI Variable", "Verdana", "Arial", "Calibri",
    "Trebuchet MS", "Tahoma", "Modern Antiqua", "Comfortaa", "Quicksand",
    "Gothic A1", "Cambria", "Times New Roman", "Georgia",
    "Comic Sans MS", "UnifrakturMaguntia"
]

DEFAULT_MONO_FONTS = [
    "Consolas", "Cascadia Mono", "Cascadia Code", "JetBrains Mono",
    "Fira Code", "Source Code Pro", "Courier New", "Lucida Sans Console",
    "Inconsolata", "Noto Sans Mono", "Doto", "Palatino Linotype",
    "Tajawal", "Didact Gothic", "MV Boli"
]#============
# LEGACY DELEGATION COMPAT SHIM (v1.10.3 port sync)
# SerenityPC's overhauled delegation routing (DELEGATION_ROUTING_MODES /
# resolve_delegation_routing_key / DEFAULT_CUSTOM_WORKFLOWS) is now canonical
# above. Local Legacy's main.py, settings_tabs.py, settings_ui.py and test
# suite still reference the pre-overhaul registry, so the old names are kept
# alive here as a backward-compat layer. Do NOT extend; migrate call sites to
# the new routing API instead. get_custom_workflow_steps is intentionally NOT
# redefined (the canonical version above wins).
#============
DELEGATION_MODES = {
    "direct_strike": {
        "label": "Direct Strike (1 specialist -> orchestrator, no compile step)",
        # Steps resolved at runtime via UtilityDispatchEngine.pick(orchestrator_level, query)
        "steps": None,
    },
    "chain": {
        "label": "Subagent Chain (ordered preset DAG)",
        "default_preset": "standard",
        "presets": {
            "standard": {
                "label": "standard (L2 Search -> L3 Store -> L5 Reason -> L3 Compile)",
                "steps": [2, 3, 5, 3],
            },
            "audit_pair": {
                "label": "audit_pair (L2 Search -> L1 Audit -> L5 Reason -> L1 Audit)",
                "steps": [2, 1, 5, 1],
            },
            "deep_proof": {
                "label": "deep_proof (L2 Search -> L5 Reason x2 -> L1 Audit -> L3 Store)",
                "steps": [2, 5, 5, 1, 3],
            },
            "dynamic": {
                "label": "dynamic (Utility Dispatch Engine decides per query)",
                # Steps resolved via UtilityDispatchEngine.evaluate(...)
                "steps": None,
            },
        },
    },
    "custom": {
        "label": "Custom Workflow (user-editable step list)",
        "default_workflow": "verify_adjust_implement",
        "seed_workflows": {
            "verify_adjust_implement": [
                {"lvl": "orchestrator", "role": "orchestrate",     "brief": "Frame the task; own the outcome."},
                {"lvl": 3,              "role": "aggregate",       "brief": "Categorize signal vs noise; stage structured context."},
                {"lvl": 5,              "role": "reason",          "brief": "First-principles analysis; verify core claims."},
                {"lvl": 1,              "role": "sanity_check",    "brief": "Fast pass: contradictions, arithmetic, schema, tone."},
                {"lvl": "orchestrator", "role": "verify_adjust",   "brief": "Reconcile findings vs reasoning; adjust the plan."},
                {"lvl": 5,              "role": "implement",       "brief": "Produce the final artifact/answer per adjusted plan."},
                {"lvl": "orchestrator", "role": "validate_report", "brief": "Validate output, annotate decisions, emit HandoffReport."},
            ],
        },
    },
}

# {key: label} maps — UI comboboxes display labels, persist keys.
DELEGATION_MODE_LABELS = {k: v["label"] for k, v in DELEGATION_MODES.items()}
DELEGATION_CHAIN_PRESET_LABELS = {
    k: v["label"] for k, v in DELEGATION_MODES["chain"]["presets"].items()
}

# Reverse maps — display LABELS back to canonical KEYS (UI persistence path).
DELEGATION_MODE_LABEL_TO_KEY = {v: k for k, v in DELEGATION_MODE_LABELS.items()}
DELEGATION_CHAIN_PRESET_LABEL_TO_KEY = {v: k for k, v in DELEGATION_CHAIN_PRESET_LABELS.items()}


def delegation_mode_label(mode_key) -> str:
    """Canonical mode KEY -> display LABEL (safe fallback: chain)."""
    key = str(mode_key or "").strip().lower()
    if key in DELEGATION_MODE_LABELS:
        return DELEGATION_MODE_LABELS[key]
    return DELEGATION_MODE_LABELS["chain"]


def delegation_mode_key(raw) -> str:
    """Display LABEL or canonical KEY -> canonical mode KEY (legacy strings migrated)."""
    s = str(raw or "").strip()
    if s in DELEGATION_MODE_LABEL_TO_KEY:
        return DELEGATION_MODE_LABEL_TO_KEY[s]
    return resolve_delegation_mode_key(s)


def delegation_preset_label(preset_key) -> str:
    """Canonical preset KEY -> display LABEL (safe fallback: standard)."""
    key = str(preset_key or "").strip().lower()
    if key in DELEGATION_CHAIN_PRESET_LABELS:
        return DELEGATION_CHAIN_PRESET_LABELS[key]
    return DELEGATION_CHAIN_PRESET_LABELS["standard"]


def delegation_preset_key(raw) -> str:
    """Display LABEL or canonical KEY -> canonical preset KEY (legacy strings migrated)."""
    s = str(raw or "").strip()
    if s in DELEGATION_CHAIN_PRESET_LABEL_TO_KEY:
        return DELEGATION_CHAIN_PRESET_LABEL_TO_KEY[s]
    return resolve_delegation_preset_key(s)


def resolve_delegation_mode_key(raw_mode, raw_preset="") -> str:
    """Canonicalize (delegation_mode, delegation_chain_preset) -> mode KEY.
    Migrates legacy display strings; never deletes user config."""
    mode = str(raw_mode or "").strip().lower()
    if mode in DELEGATION_MODES:
        return mode
    preset = str(raw_preset or "").strip().lower()
    if preset.startswith("direct_strike"):
        return "direct_strike"
    return "chain"


def resolve_delegation_preset_key(raw_preset) -> str:
    """Migrate legacy preset display strings / unknown values to canonical KEYS."""
    s = str(raw_preset or "").strip().lower()
    for key in ("standard", "audit_pair", "deep_proof", "dynamic"):
        if s == key or s.startswith(key):
            return key
    return "standard"