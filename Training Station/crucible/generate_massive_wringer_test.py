import json
import random
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

project_root = Path(__file__).resolve().parents[2]
training_station_path = project_root / "Training Station"
for p in (str(project_root), str(training_station_path)):
    if p not in sys.path:
        sys.path.insert(0, p)

from harvesters.kiwix_zim_harvester import KiwixZimHarvester

ZIM_PATHS = [
    "S:/Wikiwiki/wikipedia_en_all_nopic_2026-06.zim",
    "S:/Wikiwiki/genshin-impact.fandom.com_en_all_maxi_2026-11.zim",
    "S:/Wikiwiki/nomanssky.fandom.com_en_all_maxi_2026-11.zim",
    "S:/Wikiwiki/medlineplus.gov_en_all_2025-01.zim",
]

OUTPUT_PATH = (
    project_root
    / "Training Station"
    / "benchmarks"
    / "wringer"
    / "custom_test_banks"
    / "massive_context_wringer.json"
)

BOILERPLATE_MARKERS = (
    "medlineplus",
    "paperwork reduction act",
    "office of management and budget",
    "rockledge drive",
    "omb",
    "pra (0925",
    "padlock",
    "https://",
    ".gov website",
)

LEVEL_CONFIGS: Dict[str, Dict[str, Any]] = {
    "lvl1": {"target_chars": 4600, "max_chars": 5400, "hops": 2, "distractors": 1},
    "lvl2": {"target_chars": 8200, "max_chars": 9400, "hops": 2, "distractors": 2},
    "lvl3": {"target_chars": 12200, "max_chars": 13800, "hops": 3, "distractors": 3},
    "lvl4": {"target_chars": 16400, "max_chars": 18500, "hops": 3, "distractors": 3},
}

# 32 distinct, self-contained multi-hop + distractor + absence scenarios (8 per level).
# Format: (entity, code_a, site_b, lead_c, metric_d, absent_q, distractor_variants)
SCENARIOS: List[Dict[str, Any]] = [
    # --- LVL 1 ---
    {
        "domain": "Arctic Survey",
        "entity": "Station Borealis-4",
        "hop1": ("primary core sample", "ICE-772"),
        "hop2": ("cryo-vault", "Vault North-B"),
        "hop3": ("custodian", "Dr. Maren Lindqvist"),
        "absent": "the exact depth in meters where ICE-772 was drilled",
        "distractors": [
            ("Station Borealis-2", "ICE-779", "Vault North-A", "Dr. Henrik Lindqvist"),
            ("Station Australis-4", "ICE-772-B", "Vault South-B", "Dr. Maren Solberg"),
        ],
    },
    {
        "domain": "Maritime Logistics",
        "entity": "MV Albatross",
        "hop1": ("manifest batch", "CARGO-409"),
        "hop2": ("customs berth", "Dock 19-East"),
        "hop3": ("port inspector", "Inspector Raul Vega"),
        "absent": "the gross tonnage of MV Albatross",
        "distractors": [
            ("MV Albatross II", "CARGO-419", "Dock 19-West", "Inspector Marco Vega"),
            ("MV Petrel", "CARGO-409-R", "Dock 14-East", "Inspector Elena Vega"),
        ],
    },
    {
        "domain": "Clinical Registry",
        "entity": "Cohort Meridian-12",
        "hop1": ("compound identifier", "CMP-884"),
        "hop2": ("dispensing pharmacy", "Ward 6B Dispensary"),
        "hop3": ("lead pharmacist", "Nadia Okafor"),
        "absent": "the batch expiration date for CMP-884",
        "distractors": [
            ("Cohort Meridian-14", "CMP-889", "Ward 6A Dispensary", "Nadia Mensah"),
            ("Cohort Solstice-12", "CMP-884-X", "Ward 4B Dispensary", "Tarek Okafor"),
        ],
    },
    {
        "domain": "Grid Operations",
        "entity": "Substation Kestrel",
        "hop1": ("relay bus", "BUS-31A"),
        "hop2": ("fallback feeder", "Feeder Line 9"),
        "hop3": ("dispatch engineer", "Soren Halvorsen"),
        "absent": "the peak voltage rating of Feeder Line 9",
        "distractors": [
            ("Substation Kestrel-West", "BUS-31B", "Feeder Line 6", "Soren Lind"),
            ("Substation Falcon", "BUS-39A", "Feeder Line 19", "Mikkel Halvorsen"),
        ],
    },
    {
        "domain": "Orbital Telemetry",
        "entity": "Relay Sat-19",
        "hop1": ("transponder channel", "TX-504"),
        "hop2": ("ground dish", "Antofagasta Array 3"),
        "hop3": ("flight controller", "Yuki Takahashi"),
        "absent": "the orbital inclination angle of Relay Sat-19",
        "distractors": [
            ("Relay Sat-18", "TX-509", "Antofagasta Array 2", "Kenji Takahashi"),
            ("Relay Sat-29", "TX-504-B", "Atacama Array 3", "Yuki Morita"),
        ],
    },
    {
        "domain": "Archival Cataloging",
        "entity": "Folio Codex-33",
        "hop1": ("microfilm reel", "REEL-218"),
        "hop2": ("climate cabinet", "Drawer C-11"),
        "hop3": ("archivist", "Clara Whitfield"),
        "absent": "the original publication year of Folio Codex-33",
        "distractors": [
            ("Folio Codex-35", "REEL-219", "Drawer C-12", "Clara Whitaker"),
            ("Folio Codex-13", "REEL-218-A", "Drawer D-11", "Arthur Whitfield"),
        ],
    },
    {
        "domain": "Hydrology Audit",
        "entity": "Weir Station-7",
        "hop1": ("sensor array", "FLOW-62"),
        "hop2": ("calibration lab", "Basin Lab Annex"),
        "hop3": ("hydrologist", "Dr. Priya Nair"),
        "absent": "the annual rainfall average at Weir Station-7",
        "distractors": [
            ("Weir Station-8", "FLOW-68", "Basin Lab Main", "Dr. Priya Rao"),
            ("Weir Station-5", "FLOW-62-M", "Delta Lab Annex", "Dr. Arjun Nair"),
        ],
    },
    {
        "domain": "Botanical Vault",
        "entity": "Seed Lot-905",
        "hop1": ("cultivar code", "ORY-14"),
        "hop2": ("germination chamber", "Chamber Green-4"),
        "hop3": ("botanist", "Mateo Alvarez"),
        "absent": "the soil pH target for Chamber Green-4",
        "distractors": [
            ("Seed Lot-908", "ORY-19", "Chamber Green-2", "Mateo Alverez"),
            ("Seed Lot-950", "ORY-14-S", "Chamber Amber-4", "Sofia Alvarez"),
        ],
    },
    # --- LVL 2 ---
    {
        "domain": "Seismic Network",
        "entity": "Node Caldera-6",
        "hop1": ("geophone string", "GEO-441"),
        "hop2": ("telemetry hub", "Ridge Repeater Beta"),
        "hop3": ("field tech", "Owen Gallagher"),
        "absent": "the battery capacity in amp-hours for GEO-441",
        "distractors": [
            ("Node Caldera-9", "GEO-447", "Ridge Repeater Alpha", "Owen Callahan"),
            ("Node Basin-6", "GEO-441-C", "Valley Repeater Beta", "Liam Gallagher"),
            ("Node Caldera-3", "GEO-414", "Ridge Repeater Gamma", "Nora Gallagher"),
        ],
    },
    {
        "domain": "Aviation Maintenance",
        "entity": "Airframe N814Q",
        "hop1": ("turbine assembly", "ENG-702L"),
        "hop2": ("overhaul bay", "Hangar 5-North"),
        "hop3": ("chief inspector", "Hannah Kowalski"),
        "absent": "the total flight hours logged by ENG-702L",
        "distractors": [
            ("Airframe N814R", "ENG-702R", "Hangar 5-South", "Hannah Nowak"),
            ("Airframe N841Q", "ENG-720L", "Hangar 3-North", "David Kowalski"),
            ("Airframe N819Q", "ENG-705L", "Hangar 2-North", "Marta Kowalski"),
        ],
    },
    {
        "domain": "Marine Telemetry",
        "entity": "Buoy Pelagic-11",
        "hop1": ("salinity sonde", "SAL-308"),
        "hop2": ("shore gateway", "Cape Blanco Station"),
        "hop3": ("oceanographer", "Dr. Jonas Lindholm"),
        "absent": "the mooring chain length of Buoy Pelagic-11",
        "distractors": [
            ("Buoy Pelagic-12", "SAL-309", "Cape Verde Station", "Dr. Jonas Holm"),
            ("Buoy Benthic-11", "SAL-308-B", "Cape Blanco Annex", "Dr. Astrid Lindholm"),
            ("Buoy Pelagic-21", "SAL-380", "Point Reyes Station", "Dr. Erik Lindholm"),
        ],
    },
    {
        "domain": "Rail Signaling",
        "entity": "Junction Oakridge-3",
        "hop1": ("interlocking cabinet", "SIG-119"),
        "hop2": ("control desk", "Central Desk Delta"),
        "hop3": ("signal supervisor", "Victor Chen"),
        "absent": "the track gauge measurement at Junction Oakridge-3",
        "distractors": [
            ("Junction Oakridge-5", "SIG-118", "Central Desk Alpha", "Victor Chang"),
            ("Junction Pinehurst-3", "SIG-119-R", "North Desk Delta", "Raymond Chen"),
            ("Junction Oakridge-2", "SIG-191", "Central Desk Beta", "Grace Chen"),
        ],
    },
    {
        "domain": "Biobank Operations",
        "entity": "Protocol Helios-7",
        "hop1": ("assay plate", "PLT-550"),
        "hop2": ("freezer rack", "Cryo-Rack 12D"),
        "hop3": ("lab director", "Dr. Amara Diallo"),
        "absent": "the centrifuge RPM setting used for PLT-550",
        "distractors": [
            ("Protocol Helios-9", "PLT-558", "Cryo-Rack 12A", "Dr. Amara Traore"),
            ("Protocol Selene-7", "PLT-550-V", "Cryo-Rack 14D", "Dr. Kwame Diallo"),
            ("Protocol Helios-4", "PLT-505", "Cryo-Rack 11D", "Dr. Fatima Diallo"),
        ],
    },
    {
        "domain": "Forestry Monitoring",
        "entity": "Tower Cedar-8",
        "hop1": ("infrared camera", "CAM-231"),
        "hop2": ("dispatch zone", "Sector Timberline-4"),
        "hop3": ("ranger lead", "Caleb Morales"),
        "absent": "the elevation in feet of Tower Cedar-8",
        "distractors": [
            ("Tower Cedar-6", "CAM-238", "Sector Timberline-2", "Caleb Moreno"),
            ("Tower Spruce-8", "CAM-231-T", "Sector Ridge-4", "Elena Morales"),
            ("Tower Cedar-18", "CAM-213", "Sector Timberline-7", "Lucas Morales"),
        ],
    },
    {
        "domain": "Museum Conservation",
        "entity": "Artifact Bronze-42",
        "hop1": ("x-ray scan", "XRF-915"),
        "hop2": ("restoration bench", "Studio East-3"),
        "hop3": ("conservator", "Beatrice Moreau"),
        "absent": "the exact weight in grams of Artifact Bronze-42",
        "distractors": [
            ("Artifact Bronze-44", "XRF-918", "Studio East-1", "Beatrice Laurent"),
            ("Artifact Silver-42", "XRF-915-B", "Studio West-3", "Henri Moreau"),
            ("Artifact Bronze-24", "XRF-951", "Studio North-3", "Camille Moreau"),
        ],
    },
    {
        "domain": "Geothermal Plant",
        "entity": "Wellhead Brine-5",
        "hop1": ("pressure valve", "VLV-607"),
        "hop2": ("steam manifold", "Manifold Unit C"),
        "hop3": ("plant superintendent", "Gavin Brooks"),
        "absent": "the sulfur concentration in ppm at Wellhead Brine-5",
        "distractors": [
            ("Wellhead Brine-9", "VLV-609", "Manifold Unit A", "Gavin Hayes"),
            ("Wellhead Vapor-5", "VLV-607-H", "Manifold Unit D", "Trevor Brooks"),
            ("Wellhead Brine-2", "VLV-670", "Manifold Unit B", "Claire Brooks"),
        ],
    },
    # --- LVL 3 ---
    {
        "domain": "Deep-Sea ROV",
        "entity": "ROV Nautilus-3",
        "hop1": ("sonar pod", "SON-812"),
        "hop2": ("umbilical winch", "Winch Deck Aft-2"),
        "hop3": ("lead pilot", "Lt. Nadia Volkova"),
        "absent": "the maximum crush depth rating of SON-812",
        "distractors": [
            ("ROV Nautilus-5", "SON-819", "Winch Deck Aft-1", "Lt. Nadia Sokolova"),
            ("ROV Trident-3", "SON-812-M", "Winch Deck Fwd-2", "Lt. Sergei Volkov"),
            ("ROV Nautilus-2", "SON-821", "Winch Deck Mid-2", "Lt. Elena Volkova"),
        ],
    },
    {
        "domain": "Radio Astronomy",
        "entity": "Receiver Dish-27",
        "hop1": ("cryo-amplifier", "AMP-104K"),
        "hop2": ("correlator rack", "Rack Bay 8"),
        "hop3": ("chief astronomer", "Dr. Samuel Mensah"),
        "absent": "the bandwidth in gigahertz of AMP-104K",
        "distractors": [
            ("Receiver Dish-29", "AMP-108K", "Rack Bay 6", "Dr. Samuel Boateng"),
            ("Receiver Dish-17", "AMP-104K-L", "Rack Bay 3", "Dr. Ruth Mensah"),
            ("Receiver Dish-24", "AMP-140K", "Rack Bay 9", "Dr. Daniel Mensah"),
        ],
    },
    {
        "domain": "Tunnel Engineering",
        "entity": "Borehead Granite-9",
        "hop1": ("cutter head", "CUT-334"),
        "hop2": ("grout mixer", "Plant Portal-West"),
        "hop3": ("tunneling lead", "Marco Bellini"),
        "absent": "the daily advance rate in meters for Borehead Granite-9",
        "distractors": [
            ("Borehead Granite-6", "CUT-339", "Plant Portal-East", "Marco Rossi"),
            ("Borehead Basalt-9", "CUT-334-X", "Plant Portal-North", "Luca Bellini"),
            ("Borehead Granite-4", "CUT-343", "Plant Portal-South", "Giulia Bellini"),
        ],
    },
    {
        "domain": "Vaccine Cold-Chain",
        "entity": "Shipment Polar-15",
        "hop1": ("thermal logger", "LOG-782"),
        "hop2": ("regional depot", "Hub Anchorage-4"),
        "hop3": ("compliance officer", "Ingrid Solheim"),
        "absent": "the dry ice replenishment weight for Shipment Polar-15",
        "distractors": [
            ("Shipment Polar-18", "LOG-789", "Hub Anchorage-2", "Ingrid Haugen"),
            ("Shipment Boreal-15", "LOG-782-C", "Hub Fairbanks-4", "Anders Solheim"),
            ("Shipment Polar-11", "LOG-728", "Hub Anchorage-6", "Astrid Solheim"),
        ],
    },
    {
        "domain": "Cleanroom Fab",
        "entity": "Litho Stepper-12",
        "hop1": ("reticle stage", "RET-460"),
        "hop2": ("purge line", "Nitrogen Line N4"),
        "hop3": ("process owner", "Dr. Mei-Ling Zhou"),
        "absent": "the wafer diameter in millimeters processed by RET-460",
        "distractors": [
            ("Litho Stepper-14", "RET-465", "Nitrogen Line N2", "Dr. Mei-Ling Wu"),
            ("Litho Stepper-22", "RET-460-E", "Argon Line N4", "Dr. Wei Zhou"),
            ("Litho Stepper-10", "RET-406", "Nitrogen Line N6", "Dr. Lin Zhou"),
        ],
    },
    {
        "domain": "Alpine Meteorology",
        "entity": "Anemometer Peak-4",
        "hop1": ("barometer unit", "BAR-209"),
        "hop2": ("solar bank", "Array Ridge-7"),
        "hop3": ("station maintainer", "Lukas Gruber"),
        "absent": "the highest wind gust speed recorded by Anemometer Peak-4",
        "distractors": [
            ("Anemometer Peak-7", "BAR-204", "Array Ridge-5", "Lukas Steiner"),
            ("Anemometer Saddle-4", "BAR-209-W", "Array Valley-7", "Tobias Gruber"),
            ("Anemometer Peak-2", "BAR-290", "Array Ridge-9", "Hannah Gruber"),
        ],
    },
    {
        "domain": "Nuclear Medicine",
        "entity": "Cyclotron Bay-2",
        "hop1": ("target foil", "ISO-615"),
        "hop2": ("hot cell", "Shielded Cell 3A"),
        "hop3": ("radiation safety officer", "Dr. Rachel Goldstein"),
        "absent": "the beam current in microamperes used on ISO-615",
        "distractors": [
            ("Cyclotron Bay-4", "ISO-619", "Shielded Cell 3B", "Dr. Rachel Rosenberg"),
            ("Cyclotron Bay-1", "ISO-615-T", "Shielded Cell 1A", "Dr. David Goldstein"),
            ("Cyclotron Bay-6", "ISO-651", "Shielded Cell 5A", "Dr. Miriam Goldstein"),
        ],
    },
    {
        "domain": "Desalination Plant",
        "entity": "RO Train-8",
        "hop1": ("membrane rack", "MEM-523"),
        "hop2": ("intake screen", "Sluice Gate 2B"),
        "hop3": ("water chemist", "Tariq Al-Mansoor"),
        "absent": "the daily permeate output in cubic meters for RO Train-8",
        "distractors": [
            ("RO Train-6", "MEM-528", "Sluice Gate 2A", "Tariq Al-Rashid"),
            ("RO Train-18", "MEM-523-P", "Sluice Gate 4B", "Zaid Al-Mansoor"),
            ("RO Train-3", "MEM-532", "Sluice Gate 1B", "Layla Al-Mansoor"),
        ],
    },
    # --- LVL 4 ---
    {
        "domain": "Antarctic Traverse",
        "entity": "Convoy Ross-10",
        "hop1": ("radar sled", "GPR-901"),
        "hop2": ("fuel cache", "Depot McMurdo-7"),
        "hop3": ("expedition commander", "Capt. Alistair Finch"),
        "absent": "the ambient air temperature in Celsius at Depot McMurdo-7",
        "distractors": [
            ("Convoy Ross-12", "GPR-907", "Depot McMurdo-5", "Capt. Alistair Reid"),
            ("Convoy Weddell-10", "GPR-901-R", "Depot Palmer-7", "Capt. Malcolm Finch"),
            ("Convoy Ross-04", "GPR-910", "Depot McMurdo-9", "Capt. Eleanor Finch"),
        ],
    },
    {
        "domain": "Particle Detector",
        "entity": "Sector Calorimeter-5",
        "hop1": ("scintillator tile", "SCI-374"),
        "hop2": ("readout crate", "VME Crate 14"),
        "hop3": ("detector coordinator", "Dr. Giulia Conti"),
        "absent": "the magnetic field strength in Tesla around SCI-374",
        "distractors": [
            ("Sector Calorimeter-8", "SCI-379", "VME Crate 12", "Dr. Giulia Ferrari"),
            ("Sector Tracker-5", "SCI-374-H", "VME Crate 16", "Dr. Matteo Conti"),
            ("Sector Calorimeter-2", "SCI-347", "VME Crate 11", "Dr. Chiara Conti"),
        ],
    },
    {
        "domain": "Subsea Cable",
        "entity": "Repeater Atlantic-16",
        "hop1": ("optical amplifier", "EDFA-842"),
        "hop2": ("landing station", "Bude Terminal 2"),
        "hop3": ("network architect", "Declan Byrne"),
        "absent": "the attenuation loss in dB measured across EDFA-842",
        "distractors": [
            ("Repeater Atlantic-19", "EDFA-849", "Bude Terminal 1", "Declan Murphy"),
            ("Repeater Pacific-16", "EDFA-842-S", "Porthcurno Terminal 2", "Ciaran Byrne"),
            ("Repeater Atlantic-06", "EDFA-824", "Bude Terminal 4", "Aoife Byrne"),
        ],
    },
    {
        "domain": "Synchrotron Beamline",
        "entity": "Beamline Undulator-3",
        "hop1": ("monochromator crystal", "MONO-519"),
        "hop2": ("experimental hutch", "Hutch C-2"),
        "hop3": ("beamline scientist", "Dr. Kenji Sato"),
        "absent": "the photon flux rate recorded inside Hutch C-2",
        "distractors": [
            ("Beamline Undulator-5", "MONO-514", "Hutch C-1", "Dr. Kenji Watanabe"),
            ("Beamline Wiggler-3", "MONO-519-D", "Hutch B-2", "Dr. Haruto Sato"),
            ("Beamline Undulator-8", "MONO-591", "Hutch C-4", "Dr. Yumi Sato"),
        ],
    },
    {
        "domain": "Spaceport Launchpad",
        "entity": "Pad Ares-2B",
        "hop1": ("umbilical arm", "UMB-663"),
        "hop2": ("propellant manifold", "LOX Trench West"),
        "hop3": ("pad director", "Col. Marcus Vance"),
        "absent": "the acoustic suppression water flow rate for Pad Ares-2B",
        "distractors": [
            ("Pad Ares-2A", "UMB-668", "LOX Trench East", "Col. Marcus Sterling"),
            ("Pad Orion-2B", "UMB-663-F", "RP1 Trench West", "Col. Julian Vance"),
            ("Pad Ares-4B", "UMB-636", "LOX Trench North", "Col. Diana Vance"),
        ],
    },
    {
        "domain": "Mine Ventilation",
        "entity": "Shaft Copper-14",
        "hop1": ("methane sensor", "CH4-285"),
        "hop2": ("booster fan", "Fan Station Level-9"),
        "hop3": ("ventilation engineer", "kieran O'Sullivan"),
        "absent": "the airflow velocity in cubic feet per minute at Fan Station Level-9",
        "distractors": [
            ("Shaft Copper-16", "CH4-289", "Fan Station Level-7", "Kieran O'Connor"),
            ("Shaft Nickel-14", "CH4-285-B", "Fan Station Level-5", "Sean O'Sullivan"),
            ("Shaft Copper-04", "CH4-258", "Fan Station Level-11", "Fiona O'Sullivan"),
        ],
    },
    {
        "domain": "High-Voltage DC",
        "entity": "Converter Bipole-7",
        "hop1": ("thyristor valve", "THY-748"),
        "hop2": ("cooling tower", "Glycol Loop East"),
        "hop3": ("protection lead", "Ananya Deshmukh"),
        "absent": "the harmonic distortion percentage on Converter Bipole-7",
        "distractors": [
            ("Converter Bipole-9", "THY-741", "Glycol Loop West", "Ananya Kulkarni"),
            ("Converter Monopole-7", "THY-748-C", "Glycol Loop North", "Rohan Deshmukh"),
            ("Converter Bipole-3", "THY-784", "Glycol Loop South", "Meera Deshmukh"),
        ],
    },
    {
        "domain": "Genome Sequencing",
        "entity": "Flowcell Nova-21",
        "hop1": ("library prep kit", "LIB-930"),
        "hop2": ("compute node", "Cluster Rack G4"),
        "hop3": ("bioinformatician", "Dr. Tomas Novak"),
        "absent": "the total read depth coverage achieved for LIB-930",
        "distractors": [
            ("Flowcell Nova-24", "LIB-936", "Cluster Rack G2", "Dr. Tomas Horak"),
            ("Flowcell Pulse-21", "LIB-930-Q", "Cluster Rack F4", "Dr. Petr Novak"),
            ("Flowcell Nova-12", "LIB-903", "Cluster Rack G8", "Dr. Eva Novak"),
        ],
    },
]


def _is_clean_haystack_chunk(text: str) -> bool:
    if not text or len(text) < 160:
        return False
    low = text.lower()
    return not any(marker in low for marker in BOILERPLATE_MARKERS)


def _trim_chunk(text: str, max_len: int = 1100) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= max_len:
        return text
    cut = text.rfind(". ", 0, max_len)
    if cut >= 240:
        return text[: cut + 1]
    return text[:max_len].rstrip()


def harvest_haystack_pool(min_pool_size: int = 80) -> List[str]:
    harvester = KiwixZimHarvester("S:/Wikiwiki")
    seen: set = set()
    pool: List[str] = []

    for zp in ZIM_PATHS:
        if not Path(zp).exists():
            continue
        samples = harvester.harvest_text_samples(zp, max_samples=60, min_len=160)
        for rec in samples:
            chunk = _trim_chunk(rec.get("content", ""))
            if not _is_clean_haystack_chunk(chunk):
                continue
            sig = re.sub(r"\W+", "", chunk[:120].lower())
            if sig in seen:
                continue
            seen.add(sig)
            pool.append(chunk)

    if len(pool) < min_pool_size:
        raise RuntimeError(
            f"Insufficient clean ZIM chunks harvested ({len(pool)} < {min_pool_size})."
        )
    return pool


def _build_needles_and_distractors(
    spec: Dict[str, Any], hops: int, n_distractors: int, rng: random.Random
) -> Tuple[List[str], List[str], str, str]:
    entity = spec["entity"]
    h1_k, h1_v = spec["hop1"]
    h2_k, h2_v = spec["hop2"]
    h3_k, h3_v = spec["hop3"]
    domain = spec["domain"]

    rec_ids = [f"REC-{rng.randint(1000, 9999)}" for _ in range(3 + n_distractors)]
    needles: List[str] = [
        f"[{domain} | {rec_ids[0]}] Official Registry: {entity} is assigned {h1_k} '{h1_v}' for active operations.",
        f"[{domain} | {rec_ids[1]}] Routing Ledger: {h1_k.capitalize()} '{h1_v}' is stationed at {h2_k} '{h2_v}'.",
    ]
    if hops >= 3:
        needles.append(
            f"[{domain} | {rec_ids[2]}] Personnel Roster: {h2_k.capitalize()} '{h2_v}' is overseen by {h3_k} {h3_v}."
        )

    distractors: List[str] = []
    for idx, (d_ent, d_v1, d_v2, d_v3) in enumerate(spec["distractors"][:n_distractors]):
        rid = rec_ids[3 + idx]
        if idx % 2 == 0:
            distractors.append(
                f"[{domain} | {rid}] Parallel Notice: {d_ent} uses {h1_k} '{d_v1}' routed through {h2_k} '{d_v2}' under {h3_k} {d_v3}."
            )
        else:
            distractors.append(
                f"[{domain} | {rid}] Superseded Draft: {d_ent} was linked to {h1_k} '{d_v1}' at {h2_k} '{d_v2}' (supervised by {d_v3})."
            )

    if hops == 2:
        question = (
            f"=== QUESTION ===\n"
            f"Answer using ONLY the Context Archive above. If a requested detail is not present in the archive, "
            f"state \"Information not found in context\".\n"
            f"1) Tracing through its {h1_k}, identify the {h2_k} assigned to {entity}.\n"
            f"2) State {spec['absent']}."
        )
        reference = (
            f"{entity} uses {h1_k} {h1_v}, which is stationed at {h2_k} {h2_v}. "
            f"Information not found in context regarding {spec['absent']}."
        )
    else:
        question = (
            f"=== QUESTION ===\n"
            f"Answer using ONLY the Context Archive above. If a requested detail is not present in the archive, "
            f"state \"Information not found in context\".\n"
            f"1) Tracing from {entity} through its {h1_k} and {h2_k}, identify the {h3_k} responsible.\n"
            f"2) State {spec['absent']}."
        )
        reference = (
            f"{entity} maps to {h1_v}, which is stationed at {h2_v}, overseen by {h3_k} {h3_v}. "
            f"Information not found in context regarding {spec['absent']}."
        )

    return needles, distractors, question, reference


def _assemble_prompt(
    spec: Dict[str, Any],
    lvl_cfg: Dict[str, Any],
    haystack_pool: List[str],
    rng: random.Random,
    depth_pair: Tuple[float, ...],
) -> Dict[str, str]:
    needles, distractors, question, reference = _build_needles_and_distractors(
        spec, lvl_cfg["hops"], lvl_cfg["distractors"], rng
    )
    reserved = sum(len(x) + 2 for x in needles + distractors) + len(question) + 40
    filler_budget = max(1200, lvl_cfg["target_chars"] - reserved)

    fillers: List[str] = []
    used_chars = 0
    start_idx = rng.randrange(len(haystack_pool))
    step = 0
    while used_chars < filler_budget and step < len(haystack_pool):
        chunk = haystack_pool[(start_idx + step) % len(haystack_pool)]
        step += 1
        if used_chars + len(chunk) > filler_budget + 450 and fillers:
            break
        fillers.append(chunk)
        used_chars += len(chunk) + 2

    # Interleave needles at controlled depths (5% to 95%) and distractors nearby
    inserts: List[Tuple[int, str]] = []
    n_fill = max(1, len(fillers))
    for i, needle in enumerate(needles):
        frac = depth_pair[i % len(depth_pair)]
        pos = max(0, min(n_fill, int(round(frac * n_fill))))
        inserts.append((pos, needle))
    for j, dist in enumerate(distractors):
        frac = min(0.95, max(0.05, depth_pair[j % len(depth_pair)] + (0.07 if j % 2 == 0 else -0.07)))
        pos = max(0, min(n_fill, int(round(frac * n_fill))))
        inserts.append((pos, dist))

    # Insert from highest index to lowest so earlier indices stay valid
    blocks = list(fillers)
    for pos, text in sorted(inserts, key=lambda x: x[0], reverse=True):
        blocks.insert(pos, text)

    archive_body = "\n\n".join(blocks)
    prompt = f"=== CONTEXT ARCHIVE ===\n{archive_body}\n\n{question}"

    # Hard cap to guarantee safe fit inside Wringer 8192-token GEN_N_CTX / JUDGE_N_CTX
    max_chars = lvl_cfg["max_chars"]
    while len(prompt) > max_chars and len(blocks) > len(needles) + len(distractors) + 2:
        # Remove the longest filler block without touching needles or distractors
        protected = set(needles + distractors)
        removable = [(idx, len(b)) for idx, b in enumerate(blocks) if b not in protected]
        if not removable:
            break
        drop_idx = max(removable, key=lambda item: item[1])[0]
        blocks.pop(drop_idx)
        archive_body = "\n\n".join(blocks)
        prompt = f"=== CONTEXT ARCHIVE ===\n{archive_body}\n\n{question}"

    return {"prompt": prompt, "reference": reference}


def build_massive_wringer_bank() -> Dict[str, List[Dict[str, str]]]:
    rng = random.Random(42)
    haystack_pool = harvest_haystack_pool()
    print(f"Harvested {len(haystack_pool)} clean ZIM haystack chunks.")

    depth_schedules_2hop = [
        (0.10, 0.85),
        (0.20, 0.72),
        (0.08, 0.90),
        (0.32, 0.65),
        (0.15, 0.82),
        (0.45, 0.92),
        (0.06, 0.58),
        (0.25, 0.78),
    ]
    depth_schedules_3hop = [
        (0.06, 0.48, 0.92),
        (0.12, 0.55, 0.88),
        (0.05, 0.38, 0.94),
        (0.18, 0.62, 0.86),
        (0.09, 0.44, 0.91),
        (0.14, 0.52, 0.95),
        (0.07, 0.68, 0.89),
        (0.22, 0.50, 0.84),
    ]

    bank: Dict[str, List[Dict[str, str]]] = {}
    levels = ["lvl1", "lvl2", "lvl3", "lvl4"]
    for lvl_idx, lvl in enumerate(levels):
        cfg = LEVEL_CONFIGS[lvl]
        lvl_specs = SCENARIOS[lvl_idx * 8 : (lvl_idx + 1) * 8]
        sched = depth_schedules_2hop if cfg["hops"] == 2 else depth_schedules_3hop
        items = [
            _assemble_prompt(spec, cfg, haystack_pool, rng, sched[i])
            for i, spec in enumerate(lvl_specs)
        ]
        bank[lvl] = items

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(bank, f, indent=2, ensure_ascii=False)

    print(f"Saved {OUTPUT_PATH}")
    for lvl, items in bank.items():
        lens = [len(x["prompt"]) for x in items]
        print(f"  {lvl}: {len(items)} prompts | chars min={min(lens)} avg={sum(lens)//len(lens)} max={max(lens)}")
    return bank


if __name__ == "__main__":
    build_massive_wringer_bank()
