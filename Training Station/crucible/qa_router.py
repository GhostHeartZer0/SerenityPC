import json
import re
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

DEFAULT_FTS_DB = Path(__file__).resolve().parents[1] / "GGUForge" / "gamerenity_fts5.db"

_DOMAIN_ALIASES: Dict[str, str] = {
    "genshin-impact": "genshin",
    "genshin_impact": "genshin",
    "nomanssky": "nms",
    "no_mans_sky": "nms",
    "division2": "div2",
    "thedivision2": "div2",
}

GAMEPLAY_CATEGORIES: Dict[str, Dict[str, Any]] = {
    "multimodal_hud_voice": {
        "route": "weights",
        "purpose": "SerenityVision HUD/visor/artifact callouts and concise voice telemetry",
    },
    "tactical_combat": {
        "route": "weights",
        "purpose": "Elemental gauge, rotations, boss counterplay, directives, hunters, emergency triage",
    },
    "builds_loadouts": {
        "route": "weights",
        "purpose": "Artifacts, weapons, talents, gear sets, starship/vesper sail/hyperdrive tech",
    },
    "progression_crafting": {
        "route": "weights",
        "purpose": "Refiner ratios, expertise/filament farming, awakenings/portal mechanics, domain rules",
    },
    "world_procedural_trivia": {
        "route": "fts5",
        "purpose": "Procedural NMS systems/planets/economy/conflict, drop tables, costs, outfits, giveaways",
    },
    "lore_quest_narrative": {
        "route": "fts5",
        "purpose": "Quest narratives, NPC biographies, history, legends, dialogue, books, poems",
    },
}

_CATEGORY_RULES: List[tuple[str, tuple[str, ...]]] = [
    (
        "world_procedural_trivia",
        (
            "drop table", "drop rate", "spawn location", "mora cost", "resin cost",
            "euclid galaxy", "abikov anomaly", "conflict level", "wealth status", "economy type",
            "economic focus", "economic status", "procedurally generated", "discovered by",
            "flora can be found", "fauna found", "fauna can be", "promotional giveaway", "gift card", "youtube channel",
            "behind the scenes", "soundtrack", "anniversary celebration", "birthday", "namecard",
            "sandals", "appearance", "facial hair", "headwear", "changshan", "wears", "what pattern",
            "what color", "glyph coordinates for", "glyph sequence", "exact coordinates",
            "common chest located", "event shop", "special dish", "base dish", "adventure rank",
            "based on the provided", "based on the description", "in the provided", "according to the provided",
            "description contains", "decorative", "avatar frame", "apparel", "weapon skin",
            "souvenir", "reward list", "on the moon of", "on the planet", "oceanic world",
            "milland incursion", "aldukesci", "euclid imperial", "explorers alliance",
        ),
    ),
    (
        "lore_quest_narrative",
        (
            "in the lore", "legend regarding", "story quest", "world quest", "archon quest",
            "hangout event", "academic field", "doctorate", "christened himself", "green poison",
            "killed her sister", "dialogue", "transcript", "poem", "letter", "author", "wrote",
            "reign of", "history of", "backstory", "recommended reading", "companion claimed",
            "character story", "biography", "npc named", "talking to", "locate the npc",
            "divine name", "political transition", "conversation between", "briefing regarding",
            "abraham lincoln", "alexander hamilton", "ford's theater", "quasi-war", "agent kelso",
        ),
    ),
    (
        "multimodal_hud_voice",
        (
            "serenityvision", "screenshot", "on-screen", "hud", "analysis visor", "visor scan",
            "voice callout", "spoken", "audio cue", "indicator dot", "alert icon",
        ),
    ),
    (
        "tactical_combat",
        (
            "vaporize", "melt", "quicken", "aggravate", "spread", "swirl", "viridescent",
            "elemental gauge", "elemental reaction", "pneuma", "ousia", "annihilation reaction",
            "clockwork meka", "arkhe", "hyperbloom", "burgeon", "superconduct", "crystallize",
            "electro-charged", "overloaded", "freeze", "shatter", "rotation", "hypostasis",
            "boss", "directive", "summit", "cool skills", "ragers", "rogue agent", "hunter",
            "warhound", "rusher", "triage", "weakpoint", "emp", "foam", "sentinel", "pirate",
            "dreadnought", "starship combat", "dogfight", "what do i do", "counterplay",
            "counter ", "shield", "damage", "dps", "shred", "i-frame", "invincibility",
            "snapshot", "icd", "internal cooldown", "stagger", "jetpack", "melee-jetpack",
            "gravitino", "sac venom", "paralysis mortar", "combat scope",
        ),
    ),
    (
        "builds_loadouts",
        (
            "striker", "heartbreaker", "acs-12", "hunter's fury", "memento", "coyote", "catharsis",
            "scorpio", "capacitor", "obliterate", "headhunter", "determined", "gear set",
            "artifact", "weapon", "talent", "emblem", "marechaussee", "golden troupe", "deepwood",
            "noblesse", "tenacity", "thrilling tales", "favonius", "kazuha", "vesper sail",
            "hyperdrive", "cadmium", "emeril", "indium", "infra-knife", "phase beam", "bennett",
            "energy funnel", "particles", "energy recharge", "build", "loadout", "scaling",
            "buff", "multiplier", "crit rate", "crit dmg", "critical hit", "recalibrate",
            "shd watch", "skill tier", "solar starship", "maneuverability", "pulse engine",
            "supercharged", "adjacency",
        ),
    ),
    (
        "progression_crafting",
        (
            "refiner", "chlorine", "oxygen", "condensed carbon", "ionised cobalt",
            "printer filament", "level expertise", "weapon proficiency", "tinkering",
            "donate", "bench", "awakenings", "space anomaly", "monolith", "portal", "16 glyphs",
            "realism mode", "spiral abyss", "imaginarium theater", "co-op mode", "main mission",
            "dark zone perks", "salvaged frigate", "drop pod", "mineral extractor", "matter beam",
            "unlock", "craft", "upgrade", "progression", "walkthrough", "domain",
        ),
    ),
]


def normalize_domain(domain: str) -> str:
    """Canonicalize domain key across ZIM stems and station identifiers."""
    key = str(domain or "").strip().lower()
    return _DOMAIN_ALIASES.get(key, key)


def classify_gameplay_category(prompt: str, response: str = "") -> str:
    """Classify a QA pair into a functional gameplay category before expert/FTS5 routing."""
    blob = f"{prompt} {response}".lower()
    # Mechanics/tool override when procedural/lore keywords appear in meta-questions
    if any(k in blob for k in ("16 glyphs", "locate a portal", "printer filament", "weapon proficiency", "fts5", "serenityvision")):
        return "multimodal_hud_voice" if "serenityvision" in blob or "fts5" in blob else "progression_crafting"
    for cat, kws in _CATEGORY_RULES:
        if any(k in blob for k in kws):
            return cat
    pct_hits = len(re.findall(r"\b\d+(?:\.\d+)?%", blob))
    num_hits = len(re.findall(r"\b\d{2,}\b", blob))
    if pct_hits >= 2 or num_hits >= 3:
        return "world_procedural_trivia"
    if any(w in blob for w in ("who ", "where ", "which quest", "which npc", "what year", "how many mora")):
        return "lore_quest_narrative"
    # Strict allowlist: unrecognized/general trivia defaults to FTS5 instead of polluting weights
    return "lore_quest_narrative"


def classify_qa_route(prompt: str, response: str = "") -> str:
    """Route functional mechanics to 'weights' and lore/procedural lookup trivia to 'fts5'."""
    cat = classify_gameplay_category(prompt, response)
    return GAMEPLAY_CATEGORIES[cat]["route"]


def _ensure_fts_table(con: sqlite3.Connection) -> None:
    con.execute("CREATE VIRTUAL TABLE IF NOT EXISTS qa_fts USING fts5(id UNINDEXED, domain, prompt, response)")


def index_fts5_rows(rows: List[Dict[str, Any]], db_path: Optional[Path] = None) -> int:
    """Insert deduplicated, domain-normalized lookup/lore QA rows into SQLite FTS5 fast-index."""
    db = Path(db_path or DEFAULT_FTS_DB)
    db.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db))
    try:
        _ensure_fts_table(con)
        existing = {
            (normalize_domain(r[0]), str(r[1]))
            for r in con.execute("SELECT domain, prompt FROM qa_fts").fetchall()
        }
        inserted = 0
        for r in rows:
            dom = normalize_domain(str(r.get("domain", "")))
            prompt = str(r.get("prompt", "")).strip()
            if not prompt or (dom, prompt) in existing:
                continue
            existing.add((dom, prompt))
            con.execute(
                "INSERT INTO qa_fts(id, domain, prompt, response) VALUES (?, ?, ?, ?)",
                (str(r.get("id", "")), dom, prompt, str(r.get("response", ""))),
            )
            inserted += 1
        con.commit()
        return inserted
    finally:
        con.close()


def query_fts5(query: str, domain: Optional[str] = None, limit: int = 5, db_path: Optional[Path] = None) -> List[Dict[str, str]]:
    """Query SQLite FTS5 fast-index for exact multipliers, drop tables, lore, or coordinates."""
    db = Path(db_path or DEFAULT_FTS_DB)
    if not db.exists():
        return []
    tokens = [t for t in re.findall(r"[A-Za-z0-9]{3,}", query)][:6]
    if not tokens:
        return []
    fts_q = " OR ".join(tokens)
    con = sqlite3.connect(str(db))
    try:
        sql = "SELECT id, domain, prompt, response FROM qa_fts WHERE qa_fts MATCH ?"
        params: List[Any] = [fts_q]
        if domain:
            sql += " AND domain = ?"
            params.append(normalize_domain(domain))
        sql += " LIMIT ?"
        params.append(int(limit))
        rows = con.execute(sql, params).fetchall()
        return [{"id": r[0], "domain": r[1], "prompt": r[2], "response": r[3]} for r in rows]
    finally:
        con.close()


def route_qa_dataset(
    rows: List[Dict[str, Any]],
    *,
    db_path: Optional[Path] = None,
    fallback_to_all: bool = False,
) -> Dict[str, Any]:
    """Split harvested QA pairs into functional mechanics (weights) and lore/trivia (FTS5)."""
    weights_rows: List[Dict[str, Any]] = []
    fts_rows: List[Dict[str, Any]] = []
    categories: Dict[str, int] = {}
    for r in rows:
        p = str(r.get("prompt", ""))
        resp = str(r.get("response", ""))
        cat = classify_gameplay_category(p, resp)
        categories[cat] = categories.get(cat, 0) + 1
        if GAMEPLAY_CATEGORIES[cat]["route"] == "fts5":
            fts_rows.append(r)
        else:
            enriched = dict(r)
            enriched["category"] = cat
            weights_rows.append(enriched)
    indexed = index_fts5_rows(fts_rows, db_path=db_path) if fts_rows else 0
    out_weights = weights_rows if (weights_rows or not fallback_to_all) else list(rows)
    return {
        "weights_rows": out_weights,
        "fts_rows": fts_rows,
        "fts_indexed": indexed,
        "weights_count": len(weights_rows),
        "fts_count": len(fts_rows),
        "categories": categories,
    }


def sweep_existing_datasets_to_fts5(
    gguforge_dir: Optional[Path] = None,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Scan existing GGUForge JSONL datasets and shift all lore/procedural trivia rows into FTS5."""
    root = Path(gguforge_dir or DEFAULT_FTS_DB.parent)
    fts_rows: List[Dict[str, Any]] = []
    scanned = 0
    by_domain: Dict[str, int] = {}
    for jsonl in sorted(root.rglob("*.jsonl")):
        if "merged_hf" in jsonl.parts:
            continue
        for ln in jsonl.read_text(encoding="utf-8", errors="ignore").splitlines():
            ln = ln.strip()
            if not ln:
                continue
            try:
                r = json.loads(ln)
            except json.JSONDecodeError:
                continue
            p = str(r.get("prompt") or r.get("question") or "").strip()
            resp = str(r.get("response") or r.get("answer") or "").strip()
            if not p or not resp:
                continue
            scanned += 1
            if classify_qa_route(p, resp) == "fts5":
                dom = normalize_domain(str(r.get("domain") or ""))
                if not dom:
                    low = f"{jsonl} {p}".lower()
                    dom = "div2" if ("div2" in low or "division" in low) else ("nms" if "nms" in low else ("genshin" if "genshin" in low else "general"))
                fts_rows.append({"id": r.get("id", ""), "domain": dom, "prompt": p, "response": resp})
                by_domain[dom] = by_domain.get(dom, 0) + 1
    inserted = index_fts5_rows(fts_rows, db_path=db_path) if fts_rows else 0
    return {"scanned_rows": scanned, "fts_matched": len(fts_rows), "fts_inserted": inserted, "by_domain": by_domain}


def analyze_cycle_yield(
    eval_items: List[Dict[str, Any]],
    source_rows: List[Dict[str, Any]],
    *,
    pass_threshold: float = 60.0,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Shift failing stat/lore lookups to FTS5 and flag failing mechanics items for 2x synthetic expansion."""
    by_prompt = {str(r.get("prompt", "")): r for r in source_rows}
    shifted_to_fts: List[Dict[str, Any]] = []
    double_down_prompts: List[Dict[str, Any]] = []

    for item in eval_items:
        if float(item.get("score_pct", 0.0)) >= pass_threshold:
            continue
        p = str(item.get("prompt", ""))
        src = by_prompt.get(p) or {"id": item.get("id", ""), "domain": "", "prompt": p, "response": item.get("answer", "")}
        if classify_qa_route(p, str(src.get("response", ""))) == "fts5" or len(re.findall(r"\d+%|\d{3,}", str(src.get("response", "")))) >= 2:
            shifted_to_fts.append(src)
        else:
            double_down_prompts.append(src)

    if shifted_to_fts:
        index_fts5_rows(shifted_to_fts, db_path=db_path)

    return {
        "failed_count": len(shifted_to_fts) + len(double_down_prompts),
        "shifted_to_fts": len(shifted_to_fts),
        "double_down_count": len(double_down_prompts),
        "double_down_items": double_down_prompts,
    }


def check_cross_domain_transfer(genshin_pct: float, nms_pct: float, unified_pct: float) -> Dict[str, Any]:
    """Decide unified vs separate Genshin+NMS checkpoints from eval transfer delta."""
    avg_sep = round((genshin_pct + nms_pct) / 2.0, 2)
    delta = round(unified_pct - avg_sep, 2)
    branch = "unified" if delta >= 0.0 else "separate"
    return {
        "genshin_pct": genshin_pct,
        "nms_pct": nms_pct,
        "avg_separate_pct": avg_sep,
        "unified_pct": unified_pct,
        "transfer_delta": delta,
        "recommended_branch": branch,
    }
