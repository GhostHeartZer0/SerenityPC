# System/research_corpus_harvester.py
r"""
Offline + Online Research Knowledge Harvester for Environment M (`S:\LLM\M Data`).

Populates `S:\LLM\M Data\research_knowledge_fts5.db` (and raw JSON snapshots in `S:\LLM\M Data\corpus\`)
with:
1. Complexity Barriers (`barriers_fts`): Relativization, Natural Proofs, Algebrization, Locality/Magnification
2. Complexity Zoo (`classes_fts`): Core complexity classes, inclusions, separations, open boundaries
3. Live arXiv & ECCC Papers (`papers_fts`): cs.CC / cs.LO / math.LO papers on P vs NP, circuits, Lean 4
4. Installed Mathlib4 Declarations (`mathlib_fts`): Computability & Logic modules in S:\LLM\M Data\lean_formalizer
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import sqlite3
import time
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any, Dict, List

try:
    from System.autonomy_core import DEFAULT_KNOWLEDGE_FTS5_DB, DEFAULT_LEAN_PROJECT_DIR, EXTENDED_STORAGE_ROOT
    from System.autonomous_research_loop import ResearchKnowledgeBase
except ImportError:
    from autonomy_core import DEFAULT_KNOWLEDGE_FTS5_DB, DEFAULT_LEAN_PROJECT_DIR, EXTENDED_STORAGE_ROOT
    from autonomous_research_loop import ResearchKnowledgeBase


BARRIERS_SEED: List[Dict[str, str]] = [
    {
        "barrier_id": "relativization",
        "name": "Relativization Barrier (Baker-Gill-Solovay)",
        "citation": "DOI:10.1137/0204037",
        "formal_statement": "There exist recursive oracles A and B such that P^A = NP^A while P^B != NP^B.",
        "blocked_techniques": "Naive diagonalization, universal simulation, step-counting Turing machine reductions that treat oracle queries as black-box unit-cost steps.",
        "escape_routes": "Non-relativizing techniques inspecting circuit/computation structure directly: Arithmetization (IP=PSPACE), PCP theorem, Williams algorithmic-method (NEXP not in ACC0).",
    },
    {
        "barrier_id": "natural_proofs",
        "name": "Natural Proofs Barrier (Razborov-Rudich)",
        "citation": "DOI:10.1006/jcss.1997.1494",
        "formal_statement": "Assuming strong pseudorandom function generators exist in P/poly, no P/poly-constructive and large property of Boolean functions can distinguish hard functions from random ones to prove super-polynomial general circuit lower bounds.",
        "blocked_techniques": "Combinatorial/statistical circuit properties (switching lemmas, rank, Fourier/sensitivity measures) that hold for almost all random functions (largeness) and are efficiently testable on truth tables (constructivity).",
        "escape_routes": "Non-natural properties violating largeness (holding only for structured algebraic/explicit functions, e.g. GCT / algebraic multiplicity) or violating constructivity (non-uniform/algorithmic circuit-SAT connections, MCSP meta-complexity).",
    },
    {
        "barrier_id": "algebrization",
        "name": "Algebrization Barrier (Aaronson-Wigderson)",
        "citation": "DOI:10.1145/1490270.1490272",
        "formal_statement": "There exist oracles and low-degree algebraic extensions A~ over finite fields such that separating P vs NP or P vs BPP cannot hold relative to all (A, A~) pairs simultaneously.",
        "blocked_techniques": "Pure arithmetization + sum-check + multilinear extension arguments (which relativize to algebraic oracle extensions), including standard IP=PSPACE and MIP=NEXP proof templates.",
        "escape_routes": "Non-algebrizing techniques exploiting gate-level circuit locality, non-arithmetic Boolean structure, or local-to-global PCP/circuit-analysis amplification.",
    },
    {
        "barrier_id": "locality_magnification",
        "name": "Hardness Magnification & Locality Barrier",
        "citation": "arXiv:1810.03817",
        "formal_statement": "Weak worst-case circuit lower bounds for sparse meta-complexity problems (like MCSP or MKtP) magnify to breakthrough separations (NP not in P/poly), but standard natural/local lower-bound proofs often hit a locality barrier where low-error randomized/decision approximations fail to amplify.",
        "blocked_techniques": "Standard random-restriction or local-decision-tree reductions that lose tightness at sub-linear circuit size thresholds.",
        "escape_routes": "Non-local algebraic or algorithmic SAT-to-lower-bound reductions targeting exact-size meta-complexity (MCSP, GapMCSP).",
    },
]

COMPLEXITY_ZOO_SEED: List[Dict[str, str]] = [
    {"class_name": "P", "definition": "Decision problems solvable by a deterministic Turing machine in polynomial time O(n^k).", "inclusions": "L <= NL <= NC^1 <= P <= NP, P <= BPP <= P/poly, P <= PSPACE", "separations": "P != EXP (Time Hierarchy Theorem, Hartmanis-Stearns 1965).", "notes": "P vs NP open."},
    {"class_name": "NP", "definition": "Decision problems verifiable by a deterministic TM in poly-time given a poly-size witness (or nondeterministic poly-time).", "inclusions": "P <= NP <= PH <= PSPACE <= EXP <= NEXP", "separations": "NP != NEXP (Nondeterministic Time Hierarchy).", "notes": "SAT, CLIQUE, 3COL are NP-complete (Cook-Levin, Karp)."},
    {"class_name": "coNP", "definition": "Complements of NP languages; tautology verification.", "inclusions": "P <= coNP <= PH", "separations": "coNP != coNEXP.", "notes": "NP = coNP would collapse PH to NP."},
    {"class_name": "PH", "definition": "Polynomial Hierarchy: union of Sigma_k^P and Pi_k^P over constant alternating quantifiers.", "inclusions": "NP, coNP <= PH <= P^#P <= PSPACE", "separations": "PH collapses if P = NP or NP = coNP.", "notes": "Toda's Theorem: PH <= P^#P (DOI:10.1137/0220053)."},
    {"class_name": "P/poly", "definition": "Decision problems decidable by polynomial-size Boolean circuit families (non-uniform advice).", "inclusions": "P <= BPP <= P/poly, MA <= P/poly (Karp-Lipton if NP <= P/poly -> PH = Sigma_2^P)", "separations": "EXP not in P/poly if EXP != Sigma_2^P; MA_EXP not in P/poly.", "notes": "Non-uniform class; finite neural networks / lookup advice sit in P/poly."},
    {"class_name": "BPP", "definition": "Bounded-error probabilistic polynomial time (two-sided error <= 1/3).", "inclusions": "P <= RP, ZPP <= BPP <= Sigma_2^P cap Pi_2^P (Sipser-Gacs-Lautemann) <= P/poly", "separations": "Conjectured BPP = P under circuit lower bounds (Impagliazzo-Wigderson).", "notes": "Relativizes both ways vs NP."},
    {"class_name": "BQP", "definition": "Bounded-error quantum polynomial time (uniform quantum circuit families).", "inclusions": "BPP <= BQP <= AWPP <= PP <= PSPACE", "separations": "Oracle separation BQP not in PH (Raz-Tal 2019, STOC 2019).", "notes": "Quantum supremacy / Willow QEC does not imply NP <= BQP."},
    {"class_name": "PSPACE", "definition": "Decision problems solvable in polynomial space.", "inclusions": "P <= NP <= PH <= PSPACE = IP <= EXP", "separations": "NL != PSPACE (Space Hierarchy Theorem), L != PSPACE.", "notes": "TQBF is PSPACE-complete; IP = PSPACE (Shamir 1992)."},
    {"class_name": "EXP", "definition": "Deterministic exponential time DTIME(2^{n^O(1)}).", "inclusions": "PSPACE <= EXP <= NEXP", "separations": "P != EXP (Time Hierarchy Theorem).", "notes": "Known strict separation from P."},
    {"class_name": "NEXP", "definition": "Nondeterministic exponential time NTIME(2^{n^O(1)}).", "inclusions": "NP <= EXP <= NEXP = MIP", "separations": "NP != NEXP; NEXP not in ACC^0 (Ryan Williams 2011, DOI:10.1145/2578221).", "notes": "Key non-relativizing / non-naturalizable separation milestone."},
    {"class_name": "AC^0", "definition": "Constant-depth, polynomial-size unbounded fan-in AND/OR/NOT circuits.", "inclusions": "AC^0 < AC^0[p] < ACC^0 <= TC^0 <= NC^1 <= L <= NL <= P", "separations": "PARITY not in AC^0 (Furst-Saxe-Sipser 1984; Hastad Switching Lemma 1986).", "notes": "Tight exponential size lower bounds proven."},
    {"class_name": "ACC^0", "definition": "Constant-depth polynomial-size circuits with AND, OR, NOT, and MOD_m gates.", "inclusions": "AC^0 < ACC^0 <= TC^0 <= NC^1", "separations": "NEXP not in ACC^0 (Williams 2011); NQP not in ACC^0 (Murray-Williams 2018).", "notes": "NP not in ACC^0 remains open."},
    {"class_name": "TC^0", "definition": "Constant-depth polynomial-size threshold (MAJORITY) circuits.", "inclusions": "ACC^0 <= TC^0 <= NC^1 <= L <= P", "separations": "Open whether TC^0 = NC^1 or NEXP <= TC^0.", "notes": "Major frontier for uniform vs non-uniform circuit bounds."},
    {"class_name": "NC^1", "definition": "O(log n)-depth bounded fan-in Boolean circuits (equivalent to polynomial-size Boolean formulas).", "inclusions": "TC^0 <= NC^1 <= L <= NL <= NC <= P", "separations": "Formula size lower bounds reach ~n^{3-o(1)} (Hastad / Tal); super-polynomial separation from P open.", "notes": "Barrington's Theorem: NC^1 = bounded-width branching programs."},
    {"class_name": "L", "definition": "Deterministic log-space DSPACE(O(log n)).", "inclusions": "NC^1 <= L <= NL <= P <= PSPACE", "separations": "L != PSPACE (Space Hierarchy); SL = L (Reingold 2008).", "notes": "L vs NL vs P open."},
    {"class_name": "NL", "definition": "Nondeterministic log-space NSPACE(O(log n)).", "inclusions": "L <= NL = coNL (Immerman-Szelepcsenyi) <= NC^2 <= P", "separations": "NL != PSPACE.", "notes": "ST-CONNECTIVITY is NL-complete."},
    {"class_name": "#P", "definition": "Counting functions giving number of accepting paths of an NP machine.", "inclusions": "FP <= #P; PH <= P^#P (Toda)", "separations": "#P-complete Permanent (Valiant 1979).", "notes": "Central to algebraic & counting lower bounds."},
    {"class_name": "VP", "definition": "Valiant's algebraic P: families of polynomials of poly degree computable by poly-size arithmetic circuits.", "inclusions": "VP <= VNP", "separations": "VP != VNP is the algebraic analog of P != NP (open).", "notes": "Geometric Complexity Theory (Mulmuley-Sohoni) targets VP vs VNP."},
    {"class_name": "VNP", "definition": "Valiant's algebraic NP: exponential sums over Boolean hypercube of VP polynomials (Permanent is VNP-complete).", "inclusions": "VP <= VNP", "separations": "Monotone and multilinear arithmetic circuit separations known.", "notes": "Non-naturalizable algebraic representation route."},
    {"class_name": "MCSP", "definition": "Minimum Circuit Size Problem: given truth table of length 2^n and threshold s, decide if circuit size <= s.", "inclusions": "MCSP in NP; NP-hardness under poly-time reductions open.", "separations": "Magnification links weak MCSP bounds to NP not in P/poly.", "notes": "Central meta-complexity problem bypassing some natural-proof barriers."},
    {"class_name": "IP", "definition": "Interactive Proofs with polynomial-round prover-verifier interaction.", "inclusions": "NP, BPP <= IP = PSPACE", "separations": "IP = PSPACE (Lund-Fortnow-Karloff-Nisan & Shamir 1992).", "notes": "Classic non-relativizing arithmetization proof."},
    {"class_name": "AM", "definition": "Arthur-Merlin constant-round interactive proofs.", "inclusions": "NP, BPP <= MA <= AM <= Pi_2^P", "separations": "Graph Non-Isomorphism in AM.", "notes": "AM = NP if E requires exponential circuits (Miltersen-Vinodchandran)."},
    {"class_name": "SZK", "definition": "Statistical Zero-Knowledge proof systems.", "inclusions": "BPP <= SZK <= AM cap coAM", "separations": "Complete problems include Statistical Difference (SD).", "notes": "Unlikely to contain NP-complete problems unless PH collapses."},
    {"class_name": "mP", "definition": "Monotone Polynomial-size circuits (AND/OR gates only, no NOT gates).", "inclusions": "mP <= P/poly", "separations": "CLIQUE not in mP (Razborov 1985; Alon-Boppana 1987); exponential monotone gaps known.", "notes": "Tardos (1988) showed exponential gap between monotone and general P circuits."},
]

ARXIV_BATCH_QUERIES: List[str] = [
    '(cat:cs.CC) AND ("circuit lower bounds" OR "P vs NP" OR "ACC0" OR "natural proofs")',
    '(cat:cs.CC) AND ("relativization" OR "algebrization" OR "MCSP" OR "hardness magnification")',
    '(cat:cs.CC OR cat:cs.LO) AND ("switching lemma" OR "monotone circuit" OR "proof complexity")',
    '(cat:cs.CC) AND ("geometric complexity theory" OR "VP vs VNP" OR "Williams" OR "derandomization")',
    '(cat:cs.LO OR cat:math.LO) AND ("Lean 4" OR "Mathlib" OR "formalization" OR "computability")',
]


def harvest_arxiv_batches(kb: ResearchKnowledgeBase, per_query: int = 35) -> List[Dict[str, str]]:
    all_papers: Dict[str, Dict[str, str]] = {}
    for idx, q in enumerate(ARXIV_BATCH_QUERIES):
        try:
            papers = kb.fetch_arxiv(q, max_results=per_query, timeout_sec=20)
            for p in papers:
                all_papers[p["source_id"]] = p
            print(f"[HARVEST arXiv {idx + 1}/{len(ARXIV_BATCH_QUERIES)}] fetched {len(papers)} (unique={len(all_papers)})")
        except Exception as exc:
            print(f"[HARVEST arXiv {idx + 1}] warning: {exc}")
        if idx < len(ARXIV_BATCH_QUERIES) - 1:
            time.sleep(3.0)
    return list(all_papers.values())


def harvest_eccc_recent(limit: int = 40) -> List[Dict[str, str]]:
    """Polite RSS/XML scrape of recent ECCC technical reports (graceful fallback on network errors)."""
    import ssl
    try:
        import certifi
        ctx = ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        ctx = ssl.create_default_context()
    out: List[Dict[str, str]] = []
    for url in ("https://eccc.weizmann.ac.il/rss/all/", "https://eccc.weizmann.ac.il/rss/", "https://eccc.weizmann.ac.il/year/2026/"):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "SerenityPC-EnvironmentM/1.9"})
            with urllib.request.urlopen(req, timeout=12, context=ctx) as resp:
                data = resp.read()
            try:
                root = ET.fromstring(data)
                items = root.findall(".//item")[:limit]
                for item in items:
                    title = re.sub(r"\s+", " ", item.findtext("title", "") or "").strip()
                    link = (item.findtext("link", "") or "").strip()
                    desc = re.sub(r"<[^>]+>", " ", item.findtext("description", "") or "")
                    desc = re.sub(r"\s+", " ", desc).strip()
                    pub = (item.findtext("pubDate", "") or "")[:16]
                    m_tr = re.search(r"(TR\d{2}-\d+)", f"{title} {link}")
                    sid = f"ECCC:{m_tr.group(1)}" if m_tr else (link or title[:64])
                    if title:
                        out.append({
                            "source_id": sid,
                            "source_type": "eccc",
                            "title": title,
                            "authors": "ECCC",
                            "published": pub,
                            "categories": "cs.CC",
                            "summary": desc[:1000],
                            "url": link,
                        })
            except ET.ParseError:
                from bs4 import BeautifulSoup
                soup = BeautifulSoup(data, "html.parser")
                for a in soup.select("a[href*='/report/']"):
                    href = str(a.get("href") or "").strip()
                    m_tr = re.search(r"(\d{4})/(\d+)", href)
                    title = re.sub(r"\s+", " ", a.get_text(" ", strip=True)).strip()
                    if m_tr and len(title) >= 8:
                        sid = f"ECCC:TR{m_tr.group(1)[-2:]}-{int(m_tr.group(2)):03d}"
                        full_url = href if href.startswith("http") else f"https://eccc.weizmann.ac.il{href}"
                        out.append({
                            "source_id": sid,
                            "source_type": "eccc",
                            "title": title,
                            "authors": "ECCC",
                            "published": m_tr.group(1),
                            "categories": "cs.CC",
                            "summary": title,
                            "url": full_url,
                        })
                    if len(out) >= limit:
                        break
            if out:
                break
        except Exception as exc:
            print(f"[HARVEST ECCC] {url} notice: {exc}")
    return out


def harvest_mathlib_declarations(lean_project_dir: str = DEFAULT_LEAN_PROJECT_DIR) -> List[Dict[str, str]]:
    mathlib_root = os.path.join(lean_project_dir, ".lake", "packages", "mathlib", "Mathlib")
    if not os.path.isdir(mathlib_root):
        return []
    decls: List[Dict[str, str]] = []
    decl_re = re.compile(r"^(?:protected\s+|private\s+|noncomputable\s+)?(theorem|lemma|def|structure|inductive)\s+([A-Za-z0-9_'.]+)(.*)$")
    for sub in ("Computability", "Logic", "Data/Nat"):
        sub_dir = os.path.join(mathlib_root, sub.replace("/", os.sep))
        if not os.path.isdir(sub_dir):
            continue
        for root_dir, _dirs, files in os.walk(sub_dir):
            for fn in sorted(files):
                if not fn.endswith(".lean"):
                    continue
                fp = os.path.join(root_dir, fn)
                rel = os.path.relpath(fp, os.path.dirname(mathlib_root))[:-5].replace(os.sep, ".")
                try:
                    with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                        for line in f:
                            m = decl_re.match(line.strip())
                            if m:
                                decls.append({
                                    "module_path": rel,
                                    "declaration_name": m.group(2),
                                    "kind": m.group(1),
                                    "signature": line.strip()[:300],
                                })
                except OSError:
                    continue
    return decls


def run_full_harvest(
    db_path: str = DEFAULT_KNOWLEDGE_FTS5_DB,
    lean_project_dir: str = DEFAULT_LEAN_PROJECT_DIR,
    corpus_dir: str = os.path.join(EXTENDED_STORAGE_ROOT, "corpus"),
    fetch_online: bool = True,
) -> Dict[str, int]:
    os.makedirs(corpus_dir, exist_ok=True)
    kb = ResearchKnowledgeBase(db_path)
    kb.ensure_schema()

    with contextlib.closing(sqlite3.connect(db_path, timeout=15.0)) as conn:
        existing_barriers = {r[0] for r in conn.execute("SELECT barrier_id FROM barriers_fts").fetchall()}
        for b in BARRIERS_SEED:
            if b["barrier_id"] not in existing_barriers:
                conn.execute(
                    "INSERT INTO barriers_fts (barrier_id, name, citation, formal_statement, blocked_techniques, escape_routes) VALUES (?, ?, ?, ?, ?, ?)",
                    (b["barrier_id"], b["name"], b["citation"], b["formal_statement"], b["blocked_techniques"], b["escape_routes"]),
                )
                existing_barriers.add(b["barrier_id"])
        existing_classes = {r[0] for r in conn.execute("SELECT class_name FROM classes_fts").fetchall()}
        for c in COMPLEXITY_ZOO_SEED:
            if c["class_name"] not in existing_classes:
                conn.execute(
                    "INSERT INTO classes_fts (class_name, definition, inclusions, separations, notes) VALUES (?, ?, ?, ?, ?)",
                    (c["class_name"], c["definition"], c["inclusions"], c["separations"], c["notes"]),
                )
                existing_classes.add(c["class_name"])
        conn.commit()

    papers: List[Dict[str, str]] = []
    if fetch_online:
        papers.extend(harvest_arxiv_batches(kb))
        papers.extend(harvest_eccc_recent())
        if papers:
            kb.index_papers(papers)
            with open(os.path.join(corpus_dir, "harvested_papers.json"), "w", encoding="utf-8") as fp:
                json.dump(papers, fp, indent=2, ensure_ascii=False)

    decls = harvest_mathlib_declarations(lean_project_dir)
    if decls:
        with contextlib.closing(sqlite3.connect(db_path, timeout=15.0)) as conn:
            conn.execute("DELETE FROM mathlib_fts")
            conn.executemany(
                "INSERT INTO mathlib_fts (module_path, declaration_name, kind, signature) VALUES (?, ?, ?, ?)",
                [(d["module_path"], d["declaration_name"], d["kind"], d["signature"]) for d in decls],
            )
            conn.commit()

    with open(os.path.join(corpus_dir, "barriers_and_zoo.json"), "w", encoding="utf-8") as fp:
        json.dump({"barriers": BARRIERS_SEED, "classes": COMPLEXITY_ZOO_SEED}, fp, indent=2)

    with contextlib.closing(sqlite3.connect(db_path, timeout=15.0)) as conn:
        counts = {
            tbl: conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
            for tbl in ("barriers_fts", "classes_fts", "papers_fts", "mathlib_fts")
        }
    return counts


if __name__ == "__main__":
    summary = run_full_harvest()
    print("[HARVEST COMPLETE]", json.dumps(summary))
