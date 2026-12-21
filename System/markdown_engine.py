# System/markdown_engine.py
# High-Performance Interval-Based Markdown, Math, Table, and Code Renderer for SerenityPC.

import re
from typing import List, Tuple, Dict, Any, Optional

class MarkdownEngine:
    """
    High-performance, memory-safe markdown engine for Tkinter Text widgets.
    Parses Markdown into tagged spans using direct interval scanning without placeholders or null bytes.
    """

    SUPERSCRIPT_MAP = {
        '0': '⁰', '1': '¹', '2': '²', '3': '³', '4': '⁴',
        '5': '⁵', '6': '⁶', '7': '⁷', '8': '⁸', '9': '⁹',
        '+': '⁺', '-': '⁻', '=': '⁼', '(': '⁽', ')': '⁾',
        'n': 'ⁿ', 'i': 'ⁱ', 'x': 'ˣ', 'y': 'ʸ', 'a': 'ᵃ', 'b': 'ᵇ', 'c': 'ᶜ', 'd': 'ᵈ',
        'e': 'ᵉ', 'f': 'ᶠ', 'g': 'ᵍ', 'h': 'ʰ', 'j': 'ʲ', 'k': 'ᵏ', 'l': 'ˡ', 'm': 'ᵐ',
        'o': 'ᵒ', 'p': 'ᵖ', 'r': 'ʳ', 's': 'ˢ', 't': 'ᵗ', 'u': 'ᵘ', 'v': 'ᵛ', 'w': 'ʷ', 'z': 'ᶻ'
    }

    SUBSCRIPT_MAP = {
        '0': '₀', '1': '₁', '2': '₂', '3': '₃', '4': '₄',
        '5': '₅', '6': '₆', '7': '₇', '8': '₈', '9': '₉',
        '+': '₊', '-': '₋', '=': '₌', '(': '₍', ')': '₎',
        'a': 'ₐ', 'e': 'ₑ', 'h': 'ₕ', 'i': 'ᵢ', 'j': 'ⱼ', 'k': 'ₖ', 'l': 'ₗ',
        'm': 'ₘ', 'n': 'ₙ', 'o': 'ₒ', 'p': 'ₚ', 'r': 'ᵣ',
        's': 'ₛ', 't': 'ₜ', 'u': 'ᵤ', 'v': 'ᵥ', 'x': 'ₓ'
    }

    LATEX_SYMBOLS = {
        r'\rightarrow': '→', r'\to': '→', r'\Rightarrow': '⇒', r'\implies': '⇒',
        r'\leftarrow': '←', r'\Leftarrow': '⇐', r'\leftrightarrow': '↔', r'\Leftrightarrow': '⇔', r'\iff': '⇔',
        r'\checkmark': '✓', r'\neg': '¬', r'\neq': '≠', r'\ne': '≠',
        r'\times': '×', r'\cdot': '·', r'\div': '÷', r'\pm': '±', r'\mp': '∓',
        r'\approx': '≈', r'\sim': '~', r'\equiv': '≡', r'\cong': '≅',
        r'\le': '≤', r'\leq': '≤', r'\ge': '≥', r'\geq': '≥',
        r'\ll': '≪', r'\gg': '≫',
        r'\sum': '∑', r'\prod': '∏', r'\int': '∫', r'\iint': '∬', r'\iiint': '∭', r'\oint': '∮',
        r'\partial': '∂', r'\nabla': '∇',
        r'\in': '∈', r'\notin': '∉', r'\subset': '⊂', r'\subseteq': '⊆', r'\supset': '⊃', r'\supseteq': '⊇',
        r'\cap': '∩', r'\cup': '∪', r'\setminus': '∖',
        r'\forall': '∀', r'\exists': '∃', r'\nexists': '∄',
        r'\infty': '∞', r'\degree': '°', r'^\degree': '°', r'^\circ': '°', r'\circ': '°',
        r'^/circ': '°', r'^/degree': '°', r'/circ': '°', r'/degree': '°',
        r'\alpha': 'α', r'\beta': 'β', r'\gamma': 'γ', r'\delta': 'δ', r'\epsilon': 'ε', r'\varepsilon': 'ε',
        r'\zeta': 'ζ', r'\eta': 'η', r'\theta': 'θ', r'\vartheta': 'ϑ', r'\iota': 'ι', r'\kappa': 'κ',
        r'\lambda': 'λ', r'\mu': 'μ', r'\nu': 'ν', r'\xi': 'ξ', r'\pi': 'π', r'\varpi': 'ϖ',
        r'\rho': 'ρ', r'\varrho': 'ϱ', r'\sigma': 'σ', r'\varsigma': 'ς', r'\tau': 'τ', r'\upsilon': 'υ',
        r'\phi': 'φ', r'\varphi': 'ϕ', r'\chi': 'χ', r'\psi': 'ψ', r'\omega': 'ω',
        r'\Gamma': 'Γ', r'\Delta': 'Δ', r'\Theta': 'Θ', r'\Lambda': 'Λ', r'\Xi': 'Ξ',
        r'\Pi': 'Π', r'\Sigma': 'Σ', r'\Upsilon': 'Υ', r'\Phi': 'Φ', r'\Psi': 'Ψ', r'\Omega': 'Ω',
        r'\dots': '…', r'\ldots': '…', r'\cdots': '⋯', r'\vdots': '⋮', r'\ddots': '⋱',
        r'\hbar': 'ℏ', r'\ell': 'ℓ', r'\Re': 'ℜ', r'\Im': 'ℑ', r'\aleph': 'ℵ',
        r'\emptyset': '∅', r'\angle': '∠', r'\triangle': '△', r'\perp': '⊥', r'\parallel': '∥'
    }

    _LATEX_SYMBOLS_REGEX = re.compile(
        '|'.join(re.escape(k) for k in sorted(LATEX_SYMBOLS.keys(), key=len, reverse=True))
    )
    _FRAC_REGEX = re.compile(r'\\(?:d|t)?frac\s*\{')
    _ACCENT_REGEX = re.compile(r'\\(dot|ddot|widehat|hat|overline|bar|widetilde|tilde|overrightarrow|vec)\s*\{')
    _MACRO_REGEX = re.compile(
        r'\\(?:mathbf|mathrm|mathit|mathsf|mathtt|text|textbf|textit|textrm|textup|underline|mathbb|mathcal|mathscr|mathfrak|boldsymbol|operatorname|mbox|hbox)\s*\{'
    )
    _SQRT_REGEX = re.compile(r'\\sqrt\s*(\[[^\]]+\])?\s*\{')
    _INLINE_DISPLAY_MATH_REGEX = re.compile(r'(?s)\${2,4}(.{1,4000}?)\${2,4}|\\\[(.{1,4000}?)\\\]')
    _BLOCK_DISPLAY_MATH_REGEX = re.compile(r'\${2,4}([\s\S]{1,8000}?)\${2,4}|\\\[([\s\S]{1,8000}?)\\\]')

    _MACROS_SET = {
        'frac', 'dfrac', 'tfrac', 'sqrt', 'text', 'textbf', 'textit',
        'mathbf', 'mathrm', 'mathit', 'underline', 'mathbb', 'mathcal', 'boldsymbol',
        'left', 'right', 'quad', 'qquad', 'circ', 'degree'
    }

    _ALL_CMDS = sorted(
        {k.lstrip('^\\/') for k in LATEX_SYMBOLS.keys() if k.lstrip('^\\/').isalpha()} | _MACROS_SET,
        key=len, reverse=True
    )
    _ALL_CMDS_PATTERN = '|'.join(_ALL_CMDS)

    SLASH_SYMBOL_MAP = {
        k.lstrip('^\\/'): v for k, v in LATEX_SYMBOLS.items()
        if k.lstrip('^\\/').isalpha() and not k.startswith('^')
    }

    _STANDALONE_SLASH_EXCLUDE = {
        'to', 'in', 'sum', 'int', 'div', 'bar', 'hat', 'dot', 'vec',
        'cap', 'cup', 'sim', 'ne', 'le', 'ge', 'll', 'gg', 'ell',
        'Re', 'Im', 'angle', 'parallel', 'left', 'right', 'text', 'cdot',
        'prod', 'neg',
    }
    _STANDALONE_SLASH_CMDS = sorted(
        set(SLASH_SYMBOL_MAP.keys()) - _STANDALONE_SLASH_EXCLUDE,
        key=len, reverse=True
    )
    _STANDALONE_SLASH_PATTERN = '|'.join(_STANDALONE_SLASH_CMDS)
    STANDALONE_SLASH_REGEX = re.compile(
        r'(?:^|(?<=\s))/(' + _STANDALONE_SLASH_PATTERN + r')(?![a-zA-Z0-9_/\\])'
    )

    @staticmethod
    def _extract_balanced_braces(text: str, start_delim: str = '{', end_delim: str = '}') -> Tuple[Optional[str], int, int]:
        """Extracts content inside the first balanced { ... } pair. Returns (inner, start_pos, end_pos)."""
        start = text.find(start_delim)
        if start == -1:
            return None, -1, -1
        depth = 0
        for i in range(start, len(text)):
            if text[i] == start_delim:
                depth += 1
            elif text[i] == end_delim:
                depth -= 1
                if depth == 0:
                    return text[start + 1:i], start, i + 1
        return None, -1, -1

    @classmethod
    def convert_latex_to_unicode(cls, text: str) -> str:
        """Converts LaTeX math expressions to highly readable Unicode representations."""
        if not text:
            return ""
        s = text

        # 0. Catch-all forward-slash normalization and typos (e.g. /Delta, 4.18/text, ^/circ)
        s = re.sub(r'(?<![a-zA-Z])/(right|left)(and\b)', r'\\\1 \2', s)
        s = re.sub(r'/([a-zA-Z]+)\s*\{', r'\\\1{', s)
        s = re.sub(r'(?<![a-zA-Z])/(' + cls._ALL_CMDS_PATTERN + r')(?![a-zA-Z])', r'\\\1', s)

        # 1. Structural fractions with nested balanced braces: \frac{...}{...}
        pos = 0
        while True:
            m = cls._FRAC_REGEX.search(s, pos)
            if not m:
                break
            f_start = m.start()
            num, _, num_e = cls._extract_balanced_braces(s[f_start:])
            if num is None:
                pos = m.end()
                continue
            num_abs_e = f_start + num_e
            den_sub = s[num_abs_e:].lstrip()
            diff = len(s[num_abs_e:]) - len(den_sub)
            den, _, den_e = cls._extract_balanced_braces(den_sub)
            if den is None:
                pos = m.end()
                continue
            full_e = num_abs_e + diff + den_e

            c_num = cls.convert_latex_to_unicode(num)
            c_den = cls.convert_latex_to_unicode(den)
            if len(c_num) <= 3 and len(c_den) <= 3 and '/' not in c_num and '/' not in c_den:
                replacement = f"{c_num}/{c_den}"
            else:
                replacement = f"({c_num})/({c_den})"
            s = s[:f_start] + replacement + s[full_e:]
            pos = f_start + len(replacement)

        # 1.5 Math accents: \dot{Q} -> Q̇, \ddot{x} -> ẍ, \hat{x} -> x̂, \bar{x} -> x̄, \vec{x} -> x⃗, \tilde{x} -> x̃
        accent_map = {
            'dot': '\u0307', 'ddot': '\u0308', 'hat': '\u0302', 'widehat': '\u0302',
            'bar': '\u0304', 'overline': '\u0304', 'tilde': '\u0303', 'widetilde': '\u0303',
            'vec': '\u20d7', 'overrightarrow': '\u20d7'
        }
        pos = 0
        while True:
            m = cls._ACCENT_REGEX.search(s, pos)
            if not m:
                break
            a_start = m.start()
            a_cmd = m.group(1)
            inner, _, in_e = cls._extract_balanced_braces(s[a_start:])
            if inner is None:
                pos = m.end()
                continue
            c_inner = cls.convert_latex_to_unicode(inner.strip())
            comb = accent_map.get(a_cmd, '')
            rep_acc = (c_inner + comb) if len(c_inner) == 1 else f"{c_inner}{comb}"
            s = s[:a_start] + rep_acc + s[a_start + in_e:]
            pos = a_start + len(rep_acc)

        # 2. Formatting macros \mathbf, \text, \mathrm, etc. with balanced braces & whitespace preservation
        pos = 0
        while True:
            m = cls._MACRO_REGEX.search(s, pos)
            if not m:
                break
            m_start = m.start()
            inner, _, in_e = cls._extract_balanced_braces(s[m_start:])
            if inner is None:
                pos = m.end()
                continue
            lead_ws = re.match(r'^\s*', inner).group(0)
            trail_ws = re.search(r'\s*$', inner).group(0)
            stripped = inner.strip()
            c_inner = lead_ws + (cls.convert_latex_to_unicode(stripped) if stripped else "") + trail_ws
            s = s[:m_start] + c_inner + s[m_start + in_e:]
            pos = m_start + len(c_inner)

        # 3. Roots \sqrt[n]{x} -> ⁿ√(x), \sqrt{x} -> √(x) with balanced braces
        pos = 0
        while True:
            m = cls._SQRT_REGEX.search(s, pos)
            if not m:
                break
            r_start = m.start()
            deg = m.group(1)[1:-1].strip() if m.group(1) else ""
            brace_start = m.end() - 1
            inner, _, in_e = cls._extract_balanced_braces(s[brace_start:])
            if inner is None:
                pos = m.end()
                continue
            c_inner = cls.convert_latex_to_unicode(inner)
            sup_deg = "".join(cls.SUPERSCRIPT_MAP.get(c, c) for c in deg)
            replacement = f"{sup_deg}√({c_inner})"
            s = s[:r_start] + replacement + s[brace_start + in_e:]
            pos = r_start + len(replacement)

        # 4. Bracket modifiers \left, \right
        s = s.replace(r'\left.', '').replace(r'\right.', '')
        s = s.replace(r'\left(', '(').replace(r'\right)', ')')
        s = s.replace(r'\left[', '[').replace(r'\right]', ']')
        s = s.replace(r'\left\{', '{').replace(r'\right\}', '}')
        s = s.replace(r'\left|', '|').replace(r'\right|', '|')
        s = re.sub(r'\\(?:left|right)([\(\)\[\]\{\}\|/\\])', r'\1', s)
        s = re.sub(r'\\(?:left|right)\b', '', s)

        # 5. Spacing commands
        s = re.sub(r'\\(?:quad|qquad|,|;|!|\s)', ' ', s)

        # 6. Replace symbols via single precompiled alternation regex
        s = cls._LATEX_SYMBOLS_REGEX.sub(lambda m: cls.LATEX_SYMBOLS[m.group(0)], s)

        # 7. Convert operator limits: \sum_{i=0}^{n} -> ∑₍ᵢ₌₀₎ⁿ
        def replace_sub_limit(m):
            base, sub = m.group(1), m.group(2)
            sub_clean = "".join(cls.SUBSCRIPT_MAP.get(c, c) for c in sub)
            return f"{base}₍{sub_clean}₎"
        s = re.sub(r'([∑∏∫∬∭∮∂∇])_\{([^{}]+)\}', replace_sub_limit, s)
        s = re.sub(r'([∑∏∫∬∭∮∂∇])_([0-9a-zA-Z])', replace_sub_limit, s)

        def replace_sup_limit(m):
            base, sup = m.group(1), m.group(2)
            sup_clean = "".join(cls.SUPERSCRIPT_MAP.get(c, c) for c in sup)
            return f"{base}{sup_clean}"
        s = re.sub(r'([∑∏∫∬∭∮∂∇]₍[^₎]+₎)\^\{([^{}]+)\}', replace_sup_limit, s)
        s = re.sub(r'([∑∏∫∬∭∮∂∇]₍[^₎]+₎)\^([0-9a-zA-Z\+\-])', replace_sup_limit, s)

        # 8. Convert simple superscripts: x^2 -> x², x^{10} -> x¹⁰ (avoid partial conversion on multi-char words)
        def replace_sup(m):
            base, sup = m.group(1), m.group(2).strip()
            if all(c in cls.SUPERSCRIPT_MAP for c in sup) and (len(sup) <= 2 or not sup.isalpha()):
                sup_clean = "".join(cls.SUPERSCRIPT_MAP[c] for c in sup)
                return f"{base}{sup_clean}"
            return f"{base}^({sup})" if len(sup) > 1 else f"{base}^{sup}"
        s = re.sub(r'([^\s_\^\{])\^\{([^{}]+)\}', replace_sup, s)
        s = re.sub(r'([^\s_\^\{])\^([0-9nixy\+\-])(?![a-zA-Z0-9])', replace_sup, s)

        # 9. Convert simple subscripts: x_1 -> x₁, x_{10} -> x₁₀, \rho_{Pl} -> ρ_Pl (keep multi-letter words readable)
        def replace_sub(m):
            base, sub = m.group(1), m.group(2).strip()
            if all(c in cls.SUBSCRIPT_MAP for c in sub) and (len(sub) <= 2 or not any(c.isalpha() for c in sub)):
                sub_clean = "".join(cls.SUBSCRIPT_MAP[c] for c in sub)
                return f"{base}{sub_clean}"
            return f"{base}_({sub})" if " " in sub else f"{base}_{sub}"
        s = re.sub(r'([^\s_\^\{])_\{([^{}]+)\}', replace_sub, s)
        s = re.sub(r'([^\s_\^\{])_([0-9aehijklmnoqrstuvx])(?![a-zA-Z0-9])', replace_sub, s)

        # 10. Clean up residual backslashes on basic math
        s = re.sub(r'\\([a-zA-Z]+)', r'\1', s)
        return s.strip()

    @classmethod
    def format_gfm_table(cls, table_str: str) -> str:
        """Formats a Markdown GFM table into a clean aligned Unicode box-drawing table."""
        lines = [line.strip() for line in table_str.strip().split('\n') if line.strip()]
        if len(lines) < 2:
            return table_str

        raw_rows = []
        for line in lines:
            parts = [p.strip().replace(r'\|', '|') for p in re.split(r'(?<!\\)\|', line)]
            if line.startswith('|') and parts:
                parts = parts[1:]
            if line.endswith('|') and parts:
                parts = parts[:-1]
            raw_rows.append(parts)

        if len(raw_rows) < 2:
            return table_str

        sep_row = raw_rows[1]
        is_sep = all(re.match(r'^:?-+:?$', cell.strip()) for cell in sep_row if cell.strip())

        alignments = []
        if is_sep:
            for cell in sep_row:
                c = cell.strip()
                if c.startswith(':') and c.endswith(':'):
                    alignments.append('center')
                elif c.endswith(':'):
                    alignments.append('right')
                else:
                    alignments.append('left')
            raw_rows.pop(1)
        else:
            alignments = ['left'] * max(len(r) for r in raw_rows)

        if not raw_rows:
            return table_str

        num_cols = max(len(r) for r in raw_rows)
        for r in raw_rows:
            while len(r) < num_cols:
                r.append('')
        while len(alignments) < num_cols:
            alignments.append('left')

        col_widths = [0] * num_cols
        for r in raw_rows:
            for idx, cell in enumerate(r):
                col_widths[idx] = max(col_widths[idx], len(cell))
        col_widths = [max(w, 3) for w in col_widths]

        formatted_lines = []
        top_border = "┌" + "┬".join("─" * (w + 2) for w in col_widths) + "┐"
        formatted_lines.append(top_border)

        header_cells = []
        for idx, cell in enumerate(raw_rows[0]):
            w, align = col_widths[idx], alignments[idx]
            cell_str = cell.center(w) if align == 'center' else cell.rjust(w) if align == 'right' else cell.ljust(w)
            header_cells.append(f" {cell_str} ")
        formatted_lines.append("│" + "│".join(header_cells) + "│")

        mid_border = "├" + "┼".join("─" * (w + 2) for w in col_widths) + "┤"
        formatted_lines.append(mid_border)

        for r in raw_rows[1:]:
            row_cells = []
            for idx, cell in enumerate(r):
                w, align = col_widths[idx], alignments[idx]
                cell_str = cell.center(w) if align == 'center' else cell.rjust(w) if align == 'right' else cell.ljust(w)
                row_cells.append(f" {cell_str} ")
            formatted_lines.append("│" + "│".join(row_cells) + "│")

        bot_border = "└" + "┴".join("─" * (w + 2) for w in col_widths) + "┘"
        formatted_lines.append(bot_border)

        return "\n".join(formatted_lines)

    @classmethod
    def _parse_inline_spans(cls, text: str, base_tags: tuple) -> List[Tuple[str, tuple]]:
        """
        Direct interval scanner for inline elements:
        1. Inline code: `...`
        2. Inline math: $...$, \\(...\\)
        3. Bold-italic: ***...***, ___...___
        4. Bold: **...**, __...__
        5. Strike: ~~...~~
        6. Italic: *...*, word-boundary safe _..._
        Uses strictly non-overlapping intervals without placeholders.
        """
        if not text:
            return []

        # Find all match candidates with (start, end, rendered_text, tags, priority)
        intervals = []

        # 1. Inline code (Highest priority; never split triple-backtick fences)
        for m in re.finditer(r'(?<!`)`([^`\n]+?)`(?!`)', text):
            intervals.append((m.start(), m.end(), m.group(1), base_tags + ("md_code",), 1))

        # 2. Math display inside text: $$$$...$$$$, $$...$$, \[...\]
        for m in cls._INLINE_DISPLAY_MATH_REGEX.finditer(text):
            inner = m.group(1) if m.group(1) is not None else m.group(2)
            converted = cls.convert_latex_to_unicode(inner)
            intervals.append((m.start(), m.end(), f" {converted} ", base_tags + ("md_math_block",), 2))

        # 3. Inline math: $...$, \(...\)
        currency_pat = re.compile(r'^\s*\$?[0-9]+(?:,[0-9]{3})*(?:\.[0-9]+)?\s*$')
        for m in re.finditer(r'(?<!\\)\$([^\$\n\s](?:[^\$\n]*?[^\$\n\s])?)\$|\\\((.+?)\\\)', text):
            inner = m.group(1) if m.group(1) is not None else m.group(2)
            if inner and not currency_pat.match(inner):
                converted = cls.convert_latex_to_unicode(inner)
                intervals.append((m.start(), m.end(), converted, base_tags + ("md_math_inline",), 3))

        # 3.5 Standalone forward-slash LaTeX commands in plain text (e.g. /Delta -> Δ)
        for m in re.finditer(cls.STANDALONE_SLASH_REGEX, text):
            sym = m.group(1)
            char = cls.SLASH_SYMBOL_MAP.get(sym)
            if char:
                intervals.append((m.start(), m.end(), char, base_tags + ("md_math_inline",), 3.5))

        # 4. Bold-italic (requires delimiter boundary protection against arithmetic like 3***2)
        for m in re.finditer(r'(?<![a-zA-Z0-9_*])\*\*\*(.+?)\*\*\*(?![a-zA-Z0-9_*])|(?<![a-zA-Z0-9_])___(.+?)___(?![a-zA-Z0-9_])', text):
            inner = m.group(1) if m.group(1) is not None else m.group(2)
            intervals.append((m.start(), m.end(), inner, base_tags + ("md_bold_italic",), 4))

        # 5. Bold (requires delimiter boundary protection against math powers like 3**2)
        for m in re.finditer(r'(?<![a-zA-Z0-9_*])\*\*(.+?)\*\*(?![a-zA-Z0-9_*])|(?<![a-zA-Z0-9_])__(.+?)__(?![a-zA-Z0-9_])', text):
            inner = m.group(1) if m.group(1) is not None else m.group(2)
            intervals.append((m.start(), m.end(), inner, base_tags + ("md_bold",), 5))

        # 6. Strike
        for m in re.finditer(r'~~(.+?)~~', text):
            intervals.append((m.start(), m.end(), m.group(1), base_tags + ("md_strike",), 6))

        # 7. Italic (boundary protection strictly ensures 3*3*5*5 arithmetic multiplication is never mangled)
        for m in re.finditer(r'(?<![a-zA-Z0-9_*])\*([^\*\n\s](?:[^\*\n]*?[^\*\n\s])?)\*(?![a-zA-Z0-9_*])', text):
            intervals.append((m.start(), m.end(), m.group(1), base_tags + ("md_italic",), 7))

        for m in re.finditer(r'(?<=\s)_([^_ \n](?:[^_\n]*?[^_ \n])?)_(?=\s|[.,;:!?\)]|$)', text):
            intervals.append((m.start(), m.end(), m.group(1), base_tags + ("md_italic",), 7))

        # Resolve overlapping intervals by priority (lowest priority number wins)
        intervals.sort(key=lambda x: (x[0], x[4], -(x[1] - x[0])))
        non_overlapping = []
        last_end = 0

        for start, end, inner_txt, tags, prio in intervals:
            if start >= last_end:
                non_overlapping.append((start, end, inner_txt, tags))
                last_end = end

        # Build final spans
        spans: List[Tuple[str, tuple]] = []
        curr = 0
        for start, end, inner_txt, tags in non_overlapping:
            if start > curr:
                spans.append((text[curr:start], base_tags))
            spans.append((inner_txt, tags))
            curr = end

        if curr < len(text):
            spans.append((text[curr:], base_tags))

        return spans

    @classmethod
    def _parse_thought_inline_spans(cls, text: str, thought_tags: tuple) -> List[Tuple[str, tuple]]:
        """Parses bold/italic inside thought text using only thought-safe tags."""
        if not text:
            return []
        intervals = []
        for m in re.finditer(r'(?<![a-zA-Z0-9_*])\*\*\*(.+?)\*\*\*(?![a-zA-Z0-9_*])|(?<![a-zA-Z0-9_])___(.+?)___(?![a-zA-Z0-9_])', text):
            inner = m.group(1) if m.group(1) is not None else m.group(2)
            intervals.append((m.start(), m.end(), inner, thought_tags + ("md_thought_bold", "md_thought_italic"), 1))
        for m in re.finditer(r'(?<![a-zA-Z0-9_*])\*\*(.+?)\*\*(?![a-zA-Z0-9_*])|(?<![a-zA-Z0-9_])__(.+?)__(?![a-zA-Z0-9_])', text):
            inner = m.group(1) if m.group(1) is not None else m.group(2)
            intervals.append((m.start(), m.end(), inner, thought_tags + ("md_thought_bold",), 2))
        for m in re.finditer(r'(?<![a-zA-Z0-9_*])\*([^\*\n\s](?:[^\*\n]*?[^\*\n\s])?)\*(?![a-zA-Z0-9_*])', text):
            intervals.append((m.start(), m.end(), m.group(1), thought_tags + ("md_thought_italic",), 3))
        for m in re.finditer(r'(?<=\s)_([^_ \n](?:[^_\n]*?[^_ \n])?)_(?=\s|[.,;:!?\)]|$)', text):
            intervals.append((m.start(), m.end(), m.group(1), thought_tags + ("md_thought_italic",), 3))

        intervals.sort(key=lambda x: (x[0], x[4], -(x[1] - x[0])))
        non_overlapping = []
        last_end = 0
        for start, end, inner_txt, tags, prio in intervals:
            if start >= last_end:
                non_overlapping.append((start, end, inner_txt, tags))
                last_end = end

        spans: List[Tuple[str, tuple]] = []
        curr = 0
        for start, end, inner_txt, tags in non_overlapping:
            if start > curr:
                spans.append((text[curr:start], thought_tags))
            spans.append((inner_txt, tags))
            curr = end
        if curr < len(text):
            spans.append((text[curr:], thought_tags))
        return spans

    @classmethod
    def parse_to_spans(cls, text: str, base_tags: tuple = ("ai",), is_thought: bool = False) -> List[Tuple[str, tuple]]:
        """
        Parses raw Markdown text into tagged spans.
        Guarantees code blocks, tables, and math equations are isolated and accurately styled.
        """
        if not text:
            return []

        # Thoughts handling
        if is_thought:
            thought_tags = base_tags if "md_thought" in base_tags else base_tags + ("md_thought",)
            parts = re.split(r'(```[\w]*[ \t]*\r?\n?[\s\S]*?```|(?<!`)`[^`\n]+?`(?!`))', text)
            spans: List[Tuple[str, tuple]] = []
            for part in parts:
                if not part:
                    continue
                if part.startswith('```') and part.endswith('```'):
                    inner = re.sub(r'^```[\w]*[ \t]*\r?\n?', '', part)
                    inner = re.sub(r'\r?\n?```$', '', inner)
                    spans.append((f"\n{inner}\n", thought_tags + ("md_code",)))
                elif part.startswith('`') and part.endswith('`') and len(part) >= 2:
                    spans.append((part[1:-1], thought_tags + ("md_code",)))
                else:
                    spans.extend(cls._parse_thought_inline_spans(part, thought_tags))
            return spans

        # Phase 1: Identify all Top-Level Block Intervals (Fenced Code, Math Display, Tables)
        # Each block item: (start_idx, end_idx, block_type, data)
        blocks = []

        # 1. Fenced Code Blocks: ```lang\n...``` (tolerate missing newline after fence)
        for m in re.finditer(r'```(\w*)[ \t]*\r?\n?([\s\S]*?)```', text):
            lang = m.group(1).strip() if m.group(1) else ""
            code_content = m.group(2)
            header_str = f"[{lang.upper()}]\n" if lang else ""
            formatted_code = f"\n{header_str}{code_content.rstrip()}\n\n"
            blocks.append((m.start(), m.end(), "code", formatted_code))

        # 2. Display Math Blocks: $$$$...$$$$, $$...$$ or \[...\]
        for m in cls._BLOCK_DISPLAY_MATH_REGEX.finditer(text):
            inner = m.group(1) if m.group(1) is not None else m.group(2)
            converted = cls.convert_latex_to_unicode(inner.strip())
            formatted_math = f"\n  {converted}\n\n"
            blocks.append((m.start(), m.end(), "math_block", formatted_math))

        # Sort blocks by start index and filter overlaps
        blocks.sort(key=lambda x: x[0])
        resolved_blocks = []
        last_block_end = 0
        for b_start, b_end, b_type, b_data in blocks:
            if b_start >= last_block_end:
                resolved_blocks.append((b_start, b_end, b_type, b_data))
                last_block_end = b_end

        # Phase 2: Split text by top-level blocks and parse the intermediate text line-by-line
        final_spans: List[Tuple[str, tuple]] = []
        pos = 0

        for b_start, b_end, b_type, b_data in resolved_blocks:
            # Parse text between previous block and this block
            if b_start > pos:
                inter_text = text[pos:b_start]
                cls._parse_text_lines(inter_text, base_tags, final_spans)

            # Emit the block span directly
            if b_type == "code":
                final_spans.append((b_data, base_tags + ("md_code",)))
            elif b_type == "math_block":
                final_spans.append((b_data, base_tags + ("md_math_block",)))

            pos = b_end

        # Parse remaining text after last block
        if pos < len(text):
            inter_text = text[pos:]
            cls._parse_text_lines(inter_text, base_tags, final_spans)

        return final_spans

    @classmethod
    def _parse_text_lines(cls, text_chunk: str, base_tags: tuple, out_spans: List[Tuple[str, tuple]]) -> None:
        """Parses a text chunk (not containing fenced code blocks or display math) line by line."""
        if not text_chunk:
            return

        lines = text_chunk.split('\n')
        table_buf = []
        in_table = False

        def flush_table():
            nonlocal table_buf, in_table
            if not table_buf:
                return
            if len(table_buf) >= 2 and any(re.search(r'\|\s*:?-+-*:?\s*\|', l) or re.search(r'^:?-+-*:?$', l.replace('|', '').strip()) for l in table_buf):
                formatted = cls.format_gfm_table('\n'.join(table_buf))
                out_spans.append((f"\n{formatted}\n\n", base_tags + ("md_table",)))
            else:
                for tbl_l in table_buf:
                    cls._parse_single_line(tbl_l, base_tags, out_spans)
                    out_spans.append(("\n", base_tags))
            table_buf = []
            in_table = False

        for l_idx, line in enumerate(lines):
            stripped = line.strip()

            # Table line detection
            if '|' in line:
                if not in_table:
                    in_table = True
                table_buf.append(line)
                continue
            else:
                if in_table:
                    flush_table()

            # Empty line
            if not stripped:
                out_spans.append(("\n", base_tags))
                continue

            # Headers: #, ##, ###
            header_match = re.match(r'^(#{1,6})\s+(.*)$', line)
            if header_match:
                level = len(header_match.group(1))
                h_text = header_match.group(2)
                h_tag = "md_header_1" if level == 1 else "md_header_2" if level == 2 else "md_header_3"
                out_spans.append(("\n", base_tags))
                out_spans.extend(cls._parse_inline_spans(h_text, base_tags + (h_tag,)))
                out_spans.append(("\n", base_tags))
                continue

            # Horizontal rules
            if re.match(r'^(?:---|\*\*\*|___)\s*$', stripped):
                out_spans.append(("\n────────────────────────────────────────\n", base_tags + ("md_table",)))
                continue

            # Blockquotes: > quote
            quote_match = re.match(r'^\s*>\s*(.*)$', line)
            if quote_match:
                q_text = quote_match.group(1)
                out_spans.append(("  ▎ ", base_tags + ("md_quote",)))
                out_spans.extend(cls._parse_inline_spans(q_text, base_tags + ("md_quote",)))
                out_spans.append(("\n", base_tags))
                continue

            # Unordered lists: * item, - item, + item
            ul_match = re.match(r'^(\s*)[\*\-\+]\s+(.*)$', line)
            if ul_match:
                indent = len(ul_match.group(1)) // 2
                bullet_prefix = "  " * indent + " • "
                item_text = ul_match.group(2)
                out_spans.append((bullet_prefix, base_tags + ("md_list",)))
                out_spans.extend(cls._parse_inline_spans(item_text, base_tags + ("md_list",)))
                out_spans.append(("\n", base_tags))
                continue

            # Ordered lists: 1. item
            ol_match = re.match(r'^(\s*)(\d+\.)\s+(.*)$', line)
            if ol_match:
                indent = len(ol_match.group(1)) // 2
                num_prefix = "  " * indent + f" {ol_match.group(2)} "
                item_text = ol_match.group(3)
                out_spans.append((num_prefix, base_tags + ("md_list",)))
                out_spans.extend(cls._parse_inline_spans(item_text, base_tags + ("md_list",)))
                out_spans.append(("\n", base_tags))
                continue

            # Standard paragraph line
            cls._parse_single_line(line, base_tags, out_spans)
            if l_idx < len(lines) - 1:
                out_spans.append(("\n", base_tags))

        if in_table:
            flush_table()

    @classmethod
    def _parse_single_line(cls, line: str, base_tags: tuple, out_spans: List[Tuple[str, tuple]]) -> None:
        """Parses inline formatting for a single line."""
        spans = cls._parse_inline_spans(line, base_tags)
        out_spans.extend(spans)

    @classmethod
    def get_overlay_intervals(cls, text: str, base_tags: tuple = ("ai",), is_thought: bool = False) -> Tuple[List[Tuple[int, int, str]], List[Tuple[int, int, str, str]]]:
        """
        Parses text for a non-destructive visual tag overlay.
        Returns:
            tag_ranges: List of (char_start, char_end, tag_name) for direct styling without mutating source characters.
            replacements: List of (char_start, char_end, replacement_text, tag_name) strictly for complex visual blocks (GFM tables).
        """
        if not text:
            return [], []

        tag_ranges: List[Tuple[int, int, str]] = []
        replacements: List[Tuple[int, int, str, str]] = []

        if is_thought:
            thought_tag = "md_thought"
            tag_ranges.append((0, len(text), thought_tag))
            code_blocks = []
            for m in re.finditer(r'```(\w*)[ \t]*\r?\n?([\s\S]*?)```', text):
                code_blocks.append((m.start(), m.end()))
                tag_ranges.append((m.start(), m.end(), "md_code"))

            def _in_code_block(s_idx: int, e_idx: int) -> bool:
                return any(not (e_idx <= cs or s_idx >= ce) for cs, ce in code_blocks)

            intervals = []
            for m in re.finditer(r'(?<!`)`([^`\n]+?)`(?!`)', text):
                if not _in_code_block(m.start(), m.end()):
                    intervals.append((m.start(), m.end(), "code", 1, 1))
            for m in re.finditer(r'(?<![a-zA-Z0-9_*])\*\*\*(.+?)\*\*\*(?![a-zA-Z0-9_*])|(?<![a-zA-Z0-9_])___(.+?)___(?![a-zA-Z0-9_])', text):
                if not _in_code_block(m.start(), m.end()):
                    intervals.append((m.start(), m.end(), "bold_italic", 3, 2))
            for m in re.finditer(r'(?<![a-zA-Z0-9_*])\*\*(.+?)\*\*(?![a-zA-Z0-9_*])|(?<![a-zA-Z0-9_])__(.+?)__(?![a-zA-Z0-9_])', text):
                if not _in_code_block(m.start(), m.end()):
                    intervals.append((m.start(), m.end(), "bold", 2, 3))
            for m in re.finditer(r'(?<![a-zA-Z0-9_*])\*([^\*\n\s](?:[^\*\n]*?[^\*\n\s])?)\*(?![a-zA-Z0-9_*])', text):
                if not _in_code_block(m.start(), m.end()):
                    intervals.append((m.start(), m.end(), "italic", 1, 4))
            for m in re.finditer(r'(?<=\s)_([^_ \n](?:[^_\n]*?[^_ \n])?)_(?=\s|[.,;:!?\)]|$)', text):
                if not _in_code_block(m.start(), m.end()):
                    intervals.append((m.start(), m.end(), "italic", 1, 4))

            intervals.sort(key=lambda x: (x[0], x[4], -(x[1] - x[0])))
            last_t_end = 0
            for start, end, el_type, delim_len, _prio in intervals:
                if start >= last_t_end:
                    tag_ranges.append((start, start + delim_len, "md_hidden"))
                    if el_type == "code":
                        tag_ranges.append((start + delim_len, end - delim_len, "md_code"))
                    elif el_type == "bold_italic":
                        tag_ranges.append((start + delim_len, end - delim_len, "md_thought_bold"))
                        tag_ranges.append((start + delim_len, end - delim_len, "md_thought_italic"))
                    elif el_type == "bold":
                        tag_ranges.append((start + delim_len, end - delim_len, "md_thought_bold"))
                    elif el_type == "italic":
                        tag_ranges.append((start + delim_len, end - delim_len, "md_thought_italic"))
                    tag_ranges.append((end - delim_len, end, "md_hidden"))
                    last_t_end = end
            return tag_ranges, []

        # Phase 1: Identify top-level code blocks and display math blocks
        blocks = []
        for m in re.finditer(r'```(\w*)[ \t]*\r?\n?([\s\S]*?)```', text):
            blocks.append((m.start(), m.end(), "code", None))
        for m in re.finditer(r'\${2,4}([\s\S]+?)\${2,4}|\\\[([\s\S]+?)\\\]', text):
            inner = m.group(1) if m.group(1) is not None else m.group(2)
            converted = cls.convert_latex_to_unicode(inner.strip())
            blocks.append((m.start(), m.end(), "math_block", f"\n  {converted}\n\n"))

        blocks.sort(key=lambda x: x[0])
        resolved_blocks = []
        last_end = 0
        for b_start, b_end, b_type, b_data in blocks:
            if b_start >= last_end:
                resolved_blocks.append((b_start, b_end, b_type, b_data))
                last_end = b_end

        pos = 0
        for b_start, b_end, b_type, b_data in resolved_blocks:
            if b_start > pos:
                cls._scan_overlay_chunk(text, pos, b_start, tag_ranges, replacements)

            if b_type == "code":
                tag_ranges.append((b_start, b_end, "md_code"))
            elif b_type == "math_block":
                replacements.append((b_start, b_end, b_data, "md_math_block"))

            pos = b_end

        if pos < len(text):
            cls._scan_overlay_chunk(text, pos, len(text), tag_ranges, replacements)

        return tag_ranges, replacements

    @classmethod
    def _scan_overlay_chunk(cls, full_text: str, chunk_start: int, chunk_end: int, tag_ranges: list, replacements: list) -> None:
        """Scans a non-code text chunk and appends overlay tag ranges and table replacements."""
        chunk = full_text[chunk_start:chunk_end]
        if not chunk:
            return

        lines = chunk.split('\n')
        line_offset = chunk_start
        table_lines = []
        table_start_offset = None

        def flush_overlay_table():
            nonlocal table_lines, table_start_offset
            if not table_lines:
                return
            if len(table_lines) >= 2 and any(re.search(r'\|\s*:?-+-*:?\s*\|', l) or re.search(r'^:?-+-*:?$', l.replace('|', '').strip()) for l in table_lines):
                tbl_raw = '\n'.join(table_lines)
                formatted = cls.format_gfm_table(tbl_raw)
                tbl_end_offset = table_start_offset + len(tbl_raw)
                replacements.append((table_start_offset, tbl_end_offset, f"\n{formatted}\n\n", "md_table"))
            else:
                curr_off = table_start_offset
                for l in table_lines:
                    cls._scan_overlay_line(l, curr_off, tag_ranges, replacements=replacements)
                    curr_off += len(l) + 1
            table_lines = []
            table_start_offset = None

        for line in lines:
            line_len = len(line)

            if '|' in line:
                if table_start_offset is None:
                    table_start_offset = line_offset
                table_lines.append(line)
                line_offset += line_len + 1
                continue
            else:
                if table_lines:
                    flush_overlay_table()

            # Headers: #, ##, ###
            header_match = re.match(r'^(#{1,6})\s+(.*)$', line)
            if header_match:
                level = len(header_match.group(1))
                h_tag = "md_header_1" if level == 1 else "md_header_2" if level == 2 else "md_header_3"
                prefix_len = header_match.start(2)
                tag_ranges.append((line_offset, line_offset + prefix_len, "md_hidden"))
                tag_ranges.append((line_offset + prefix_len, line_offset + line_len, h_tag))
                cls._scan_overlay_line(header_match.group(2), line_offset + prefix_len, tag_ranges, replacements=replacements)
                line_offset += line_len + 1
                continue

            # Blockquotes: > quote
            quote_match = re.match(r'^(\s*>\s*)(.*)$', line)
            if quote_match:
                prefix_len = len(quote_match.group(1))
                tag_ranges.append((line_offset, line_offset + prefix_len, "md_hidden"))
                tag_ranges.append((line_offset + prefix_len, line_offset + line_len, "md_quote"))
                cls._scan_overlay_line(quote_match.group(2), line_offset + prefix_len, tag_ranges, replacements=replacements)
                line_offset += line_len + 1
                continue

            # Unordered & Ordered lists
            list_match = re.match(r'^(\s*[\*\-\+]\s+|\s*\d+\.\s+)(.*)$', line)
            if list_match:
                prefix_len = len(list_match.group(1))
                tag_ranges.append((line_offset, line_offset + prefix_len, "md_list"))
                cls._scan_overlay_line(list_match.group(2), line_offset + prefix_len, tag_ranges, replacements=replacements)
                line_offset += line_len + 1
                continue

            # Standard line
            cls._scan_overlay_line(line, line_offset, tag_ranges, replacements=replacements)
            line_offset += line_len + 1

        if table_lines:
            flush_overlay_table()

    @classmethod
    def _scan_overlay_line(cls, line: str, line_offset: int, tag_ranges: list, replacements: list = None) -> None:
        """Scans inline formatting in a single line and appends non-destructive tag intervals or replacements."""
        if not line:
            return

        intervals = []

        # 1. Inline code: `...` (never split triple-backtick fences)
        for m in re.finditer(r'(?<!`)`([^`\n]+?)`(?!`)', line):
            intervals.append((m.start(), m.end(), "code", 1, 1, None))

        # 1.5 Inline math: $...$ or \(...\) (avoid matching pure currency like $100 or $596,046,447,753,906)
        currency_pat = re.compile(r'^\s*\$?[0-9]+(?:,[0-9]{3})*(?:\.[0-9]+)?\s*$')
        for m in re.finditer(r'(?<!\\)\$([^\$\n\s](?:[^\$\n]*?[^\$\n\s])?)\$|\\\((.+?)\\\)', line):
            inner = m.group(1) if m.group(1) is not None else m.group(2)
            if inner and not currency_pat.match(inner):
                delim_len = 2 if m.group(0).startswith(r'\(') else 1
                intervals.append((m.start(), m.end(), "math_inline", delim_len, 1.5, inner))

        # 1.6 Standalone forward-slash LaTeX symbols in text (e.g. /Delta -> Δ)
        for m in re.finditer(cls.STANDALONE_SLASH_REGEX, line):
            sym = m.group(1)
            char = cls.SLASH_SYMBOL_MAP.get(sym)
            if char:
                intervals.append((m.start(), m.end(), "slash_symbol", 0, 1.6, char))

        # 2. Bold-italic: ***...*** or ___...___
        for m in re.finditer(r'(?<![a-zA-Z0-9_*])\*\*\*(.+?)\*\*\*(?![a-zA-Z0-9_*])|(?<![a-zA-Z0-9_])___(.+?)___(?![a-zA-Z0-9_])', line):
            intervals.append((m.start(), m.end(), "bold_italic", 3, 2, None))

        # 3. Bold: **...** or __...__
        for m in re.finditer(r'(?<![a-zA-Z0-9_*])\*\*(.+?)\*\*(?![a-zA-Z0-9_*])|(?<![a-zA-Z0-9_])__(.+?)__(?![a-zA-Z0-9_])', line):
            intervals.append((m.start(), m.end(), "bold", 2, 3, None))

        # 4. Strike: ~~...~~
        for m in re.finditer(r'~~(.+?)~~', line):
            intervals.append((m.start(), m.end(), "strike", 2, 4, None))

        # 5. Italic: *...* or _..._ (strictly boundary protected against 3*3*5*5)
        for m in re.finditer(r'(?<![a-zA-Z0-9_*])\*([^\*\n\s](?:[^\*\n]*?[^\*\n\s])?)\*(?![a-zA-Z0-9_*])', line):
            intervals.append((m.start(), m.end(), "italic", 1, 5, None))

        for m in re.finditer(r'(?<=\s)_([^_ \n](?:[^_\n]*?[^_ \n])?)_(?=\s|[.,;:!?\)]|$)', line):
            intervals.append((m.start(), m.end(), "italic", 1, 5, None))

        # Resolve overlaps by priority
        intervals.sort(key=lambda x: (x[0], x[4], -(x[1] - x[0])))
        last_end = 0
        for item in intervals:
            start, end, el_type, delim_len, prio = item[0], item[1], item[2], item[3], item[4]
            extra_data = item[5] if len(item) > 5 else None
            if start >= last_end:
                abs_s = line_offset + start
                abs_e = line_offset + end
                if el_type == "math_inline" and replacements is not None:
                    converted = cls.convert_latex_to_unicode(extra_data)
                    replacements.append((abs_s, abs_e, converted, "md_math_inline"))
                elif el_type == "slash_symbol" and replacements is not None:
                    replacements.append((abs_s, abs_e, extra_data, "md_math_inline"))
                else:
                    tag_name = (
                        "md_code" if el_type == "code" else
                        "md_math_inline" if el_type == "math_inline" else
                        "md_bold_italic" if el_type == "bold_italic" else
                        "md_bold" if el_type == "bold" else
                        "md_strike" if el_type == "strike" else
                        "md_italic"
                    )
                    if el_type == "slash_symbol":
                        tag_ranges.append((abs_s, abs_e, "md_math_inline"))
                    else:
                        tag_ranges.append((abs_s, abs_s + delim_len, "md_hidden"))
                        tag_ranges.append((abs_s + delim_len, abs_e - delim_len, tag_name))
                        tag_ranges.append((abs_e - delim_len, abs_e, "md_hidden"))
                last_end = end

