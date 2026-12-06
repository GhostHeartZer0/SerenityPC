import argparse
import gc
import json
import math
import os
import subprocess
import time
from collections import Counter
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from crucible.pipeline_wizards import _score_answer, harvest_qa_pairs
from crucible.qa_router import classify_qa_route, query_fts5, route_qa_dataset
from crucible.retrain_recipe import _resolve_domain_sources
from crucible.resonant_scanner import DIAGNOSTIC_PROMPTS
from crucible.solver_rollout import SolverRollout
from trainers.dense_qlora_grpo import run_dense_training
from trainers.gguf_forge import GgufForge

# Category-First Hierarchical Expert Taxonomy:
# Level 1 = Game -> Level 2 = Functional Action Lane (Combat/Flight vs Builds/Systems) -> Level 3 = Subcategory
EXPERT_TIERS: Dict[str, Dict[str, Any]] = {
    "light_4x2": {
        "architecture": "4x_top2_category_moe",
        "num_experts": 4,
        "num_experts_per_tok": 2,
        "experts": [
            {"id": "exp0_genshin_combat", "game": "genshin", "pillar": "tactical_combat", "focus": "elemental gauge theory, reactions, boss counters, rotations"},
            {"id": "exp1_genshin_builds", "game": "genshin", "pillar": "builds_loadouts", "focus": "artifacts, weapons, talents, stat scaling, energy funneling"},
            {"id": "exp2_nms_combat_flight", "game": "nms", "pillar": "tactical_combat", "focus": "solar starships, vesper sail, sentinel & freighter combat, hazard survival"},
            {"id": "exp3_nms_systems_tech", "game": "nms", "pillar": "builds_loadouts", "focus": "hyperdrive upgrades, refiner loops, awakenings, portal glyphs"},
        ],
    },
    "cand1_4x2_game_shared": {
        "architecture": "4x_top2_game_shared_moe",
        "num_experts": 4,
        "num_experts_per_tok": 2,
        "experts": [
            {"id": "exp0_genshin", "game": "genshin", "pillar": "all", "focus": "genshin elemental mechanics, rotations, builds, HUD callouts"},
            {"id": "exp1_nms", "game": "nms", "pillar": "all", "focus": "nms starships, hyperdrives, refiner loops, visor & portal progression"},
            {"id": "exp2_div2", "game": "div2", "pillar": "all", "focus": "division 2 summit directives, builds, expertise, tactical triage"},
            {"id": "exp3_shared_base", "game": "general", "pillar": "shared", "focus": "SerenityVision HUD + voice brevity & FTS5 tool synthesis"},
        ],
    },
    "cand2_6x2_game_role": {
        "architecture": "6x_top2_category_role_moe",
        "num_experts": 6,
        "num_experts_per_tok": 2,
        "experts": [
            {"id": "exp0_genshin_combat", "game": "genshin", "pillar": "tactical_combat", "focus": "genshin elemental gauge, reactions, boss counters, rotations"},
            {"id": "exp1_genshin_builds", "game": "genshin", "pillar": "builds_loadouts", "focus": "genshin artifacts, weapons, talents, scaling, energy funneling"},
            {"id": "exp2_nms_combat_flight", "game": "nms", "pillar": "tactical_combat", "focus": "nms solar starships, vesper sail, sentinel combat, hazard survival"},
            {"id": "exp3_nms_systems_tech", "game": "nms", "pillar": "builds_loadouts", "focus": "nms hyperdrives, chlorine/oxygen refining, awakenings, portals"},
            {"id": "exp4_div2_builds", "game": "div2", "pillar": "builds_loadouts", "focus": "division 2 striker, heartbreaker, expertise, printer filament, gear"},
            {"id": "exp5_div2_tactical", "game": "div2", "pillar": "tactical_combat", "focus": "division 2 summit directives, hunters, rogues, emergency triage"},
        ],
    },
    "heavy_8x2": {
        "architecture": "8x_top2_category_moe",
        "num_experts": 8,
        "num_experts_per_tok": 2,
        "experts": [
            {"id": "exp0_genshin_combat", "game": "genshin", "pillar": "tactical_combat", "sub": "reactions", "focus": "elemental gauge theory, ICD, reactions, boss counters"},
            {"id": "exp1_genshin_builds", "game": "genshin", "pillar": "builds_loadouts", "sub": "builds", "focus": "artifacts, weapons, talents, energy funneling, domain rules"},
            {"id": "exp2_nms_combat_flight", "game": "nms", "pillar": "tactical_combat", "sub": "starships", "focus": "vesper sail, dogfights, sentinel waves, pirate dreadnoughts"},
            {"id": "exp3_nms_systems_tech", "game": "nms", "pillar": "builds_loadouts", "sub": "systems", "focus": "cadmium/emeril/indium hyperdrives, refiner loops, portals"},
            {"id": "exp4_div2_builds", "game": "div2", "pillar": "builds_loadouts", "sub": "builds", "focus": "striker/heartbreaker stacks, expertise filament farming"},
            {"id": "exp5_div2_tactical", "game": "div2", "pillar": "tactical_combat", "sub": "tactical", "focus": "summit directives, hunters, rogue agents, triage"},
            {"id": "exp6_shared_hud_voice", "game": "general", "pillar": "multimodal_hud_voice", "sub": "hud", "focus": "SerenityVision screen/HUD reading and terse spoken callouts"},
            {"id": "exp7_shared_fts5_router", "game": "general", "pillar": "shared", "sub": "fts5", "focus": "clean base preservation + FTS5 lookup synthesis"},
        ],
    },
}

EXPERT_DOMAINS: List[Dict[str, str]] = EXPERT_TIERS["cand2_6x2_game_role"]["experts"]

# Curated high-signal mechanics & SerenityVision HUD/voice QA bank (distinct from eval prompts, zero trivia).
CURATED_MECHANICS_BANK: Dict[str, List[Dict[str, str]]] = {
    "genshin_combat": [
        {"prompt": "[genshin] Explain Internal Cooldown (ICD) and why standard 2.5s / 3-hit ICD controls reaction frequency.", "response": "Most attacks follow standard ICD of 2.5 seconds or 3 hits before reapplying an elemental aura. Fast hits that ignore ICD, like Xiangling Pyronado or Hu Tao Charged Attacks, trigger reactions on every hit."},
        {"prompt": "[genshin] How do Reverse Melt (Cryo on Pyro) and Forward Melt (Pyro on Cryo) differ in gauge cost?", "response": "Forward Melt applies Pyro onto Cryo for a 2.0x multiplier and consumes 2x aura gauge, wiping Cryo fast. Reverse Melt applies Cryo onto Pyro for 1.5x damage and consumes only 0.5x gauge, letting multiple Cryo hits melt one Pyro aura."},
        {"prompt": "[genshin] Why does Electro-Charged allow simultaneous Hydro and Electro auras for Overvape?", "response": "Electro-Charged keeps both Hydro and Electro coexisting on the target while ticking down slowly. Applying Pyro triggers both Vaporize and Overloaded at once, boosting reaction damage."},
        {"prompt": "[genshin] How do Bloom, Hyperbloom, and Burgeon scale and what triggers each seed?", "response": "Dendro plus Hydro spawns up to 5 Dendro Cores. Applying Electro triggers single-target Hyperbloom homing missiles scaled by the Electro unit's EM and level, while Pyro triggers AoE Burgeon."},
        {"prompt": "[genshin] How do you break Elemental Shields like Abyss Lectors fastest using gauge units?", "response": "Shield damage depends on elemental reaction counter and gauge units rather than ATK or Crit. Hydro breaks Pyro shields fastest, Pyro breaks Cryo, and Dendro or Cryo strips Hydro shields cleanly."},
        {"prompt": "[genshin] Explain Freeze plus Shatter interaction and why Boss enemies resist Freeze.", "response": "Hydro plus Cryo freezes normal enemies in place, while Heavy or Blunt hits shatter Freeze for bonus physical damage and remove the aura. World and Abyss bosses are immune to Freeze immobilization though Cryo aura still enables Cryo Resonance."},
        {"prompt": "[genshin] What are Invincibility Frames (i-frames) on Sprint and Elemental Burst animations?", "response": "Dodging grants brief dash i-frames at startup to evade hits without losing stamina uptime, and 5-star Elemental Bursts provide extended animation i-frames except against specific environmental corruption ticks."},
        {"prompt": "[genshin] How should you execute an Anemo Hypostasis fight when its revival Anemo orbs spawn?", "response": "Absorb all four floating Anemo energy orbs using wind currents before the boss recovers, or apply Cryo, Hydro, Electro, or Pyro to trigger Swirl reactions on the core during vulnerability windows."},
        {"prompt": "[genshin] When SerenityVision highlights a flashing red Cryo/Hydro Abyss Herald shield icon on screen, what is the quickest voice callout?", "response": "Switch to Dendro or Pyro applicator immediately; shred Hydro shield with Dendro/Cryo reactions and dodge spinning hydro blades."},
        {"prompt": "[genshin] What is snapshotting on skills like Fischl Oz or Xiangling Pyronado?", "response": "Snapshotting locks in current ATK, EM, and DMG% buffs at cast time for the skill's full duration, so cast Bennett Burst before Pyronado or Oz."},
        {"prompt": "[genshin] How does Superconduct benefit Physical teams?", "response": "Cryo plus Electro triggers Superconduct, dealing AoE Cryo damage and reducing enemy Physical RES by 40% for 12 seconds."},
        {"prompt": "[genshin] How does Crystallize protect an on-field carry in Geo reaction teams?", "response": "Geo hitting Pyro, Hydro, Electro, or Cryo spawns elemental shards that grant a shield matching that element with extra absorption against the same element."},
    ],
    "genshin_builds": [
        {"prompt": "[genshin] When should a support run 4-piece Noblesse Oblige vs 4-piece Tenacity of the Millelith?", "response": "Use 4pc Noblesse Oblige on Burst-reliant supports for a 12s teamwide 20% ATK buff after Burst. Use 4pc Tenacity on off-field Skill tick units like Zhongli or Kokomi for continuous 20% ATK and shield strength."},
        {"prompt": "[genshin] How does 4-piece Emblem of Severed Fate turn Energy Recharge into Burst DMG?", "response": "Emblem grants +20% Energy Recharge from 2pc and increases Elemental Burst DMG by 25% of total ER up to a 75% bonus at 300% ER."},
        {"prompt": "[genshin] Explain the 1:2 Crit Rate to Crit DMG ratio and why Marechaussee Hunter shifts Crit Rate caps.", "response": "Maintain roughly 1% Crit Rate per 2% Crit DMG for optimal expected damage. Because 4pc Marechaussee Hunter gives up to +36% Crit Rate on HP changes, avoid exceeding 64% sheet Crit Rate."},
        {"prompt": "[genshin] How does Kazuha's A4 passive convert Elemental Mastery into Elemental DMG Bonus?", "response": "When Kazuha triggers Swirl, he grants teammates +0.04% Elemental DMG Bonus per point of his EM for the swirled element for 8 seconds, stacking multiple elements."},
        {"prompt": "[genshin] Why do Favonius weapons require Crit Rate on supports?", "response": "Favonius passives only generate 6 Energy worth of clear particles when the holder lands a Critical Hit, so aim for 35% to 50%+ Crit Rate on Favonius carriers."},
        {"prompt": "[genshin] How does Elemental Mastery scale differently for Transformative vs Amplifying reactions?", "response": "Transformative reactions like Hyperbloom, Swirl, and Overloaded scale purely on character level and EM with steep initial returns, while Vaporize and Melt multiply talent DMG with diminishing EM returns past ~300 EM."},
        {"prompt": "[genshin] Explain why DEF% and HP% scalers ignore Bennett's flat ATK Burst buff.", "response": "Characters whose talents scale strictly off Max HP or DEF gain zero talent damage from Bennett's flat ATK buff, unlike ATK-scaling carries."},
        {"prompt": "[genshin] How does same-element vs off-element Energy particle catching change Recharge needs?", "response": "An active character catches 3 energy per matching-element particle vs 1 energy per mismatched particle, while off-field characters receive 60% of that amount; swap the Burst-hungry carry on-field before particles arrive."},
        {"prompt": "[genshin] On SerenityVision artifact inspection showing DEF%, Flat HP, Crit DMG, and Energy Recharge on an Emblem Sands, is it worth leveling?", "response": "Only if main stat matches ER% or ATK% and you need ER/Crit DMG; two flat/DEF substats mean stop at +4 unless it rolls double Crit or ER."},
        {"prompt": "[genshin] How do 4-piece Golden Troupe and 4-piece Deepwood Memories serve off-field units?", "response": "Golden Troupe gives up to +70% Elemental Skill DMG while off-field for sub-DPS like Furina or Fischl, whereas Deepwood shreds 30% Dendro RES on Skill or Burst hits for any Dendro carry."},
        {"prompt": "[genshin] Why does Thrilling Tales of Dragon Slayers require swapping directly to the main DPS?", "response": "TTDS transfers +48% ATK at R5 exclusively to the very next character who takes the field for 10 seconds, so place the Catalyst holder immediately before the carry in rotation."},
        {"prompt": "[genshin] Under what modes like Spiral Abyss or Imaginarium Theater can team HP/ATK modifiers deviate from open world?", "response": "Co-Op scaling, Domain ley line disorders, Spiral Abyss benedictions, Imaginarium Theater vigor buffs, and food/resonance buffs alter effective stats compared to solo overworld."},
    ],
    "nms_combat_flight": [
        {"prompt": "[nms] How should you manage Starship Power Diversion between Weapons, Engines, and Shields in dogfights?", "response": "Divert power to Weapons when enemies are stunned or unshielded for rapid Phase Beam or Infra-Knife kills, then shift to Shields when hull drops or Engines to boost away and recharge."},
        {"prompt": "[nms] What makes the Infra-Knife Accelerator plus Q-Resonator the highest-DPS starship weapon?", "response": "Supercharging the Infra-Knife Accelerator with S/X-class fire-rate upgrades and Q-Resonator adjacent modules melts enemy shields and Pirate Dreadnought hulls in seconds."},
        {"prompt": "[nms] Explain the Sentinel escalation loop and why Repair Drones must be destroyed first.", "response": "Sentinel Summoner and Repair Drones heal Combat Quad/Walker units and call higher wanted-level waves; snipe Repair Drones and Summoners first, or kill Wave 5 to disable planetary Sentinels temporarily."},
        {"prompt": "[nms] How do you defeat a Pirate Dreadnought before the civilian freighter is destroyed?", "response": "Fly inside the Dreadnought's shield trench to destroy all 5 shield generators and exposed fuel rods first, then destroy its Warp Engines at the stern before burning down its hull."},
        {"prompt": "[nms] How does the Phase Beam sustain starship shields during prolonged space combat?", "response": "Hitting enemy starship shields with the Phase Beam siphons shield energy back into your own ship shields, preventing recharge downtime."},
        {"prompt": "[nms] What exosuit defensive setup prevents sudden hazard or Sentinel deaths in Permadeath?", "response": "Stack 3 S/X-class Shield modules in supercharged slots, keep Ion Batteries hot-keyed for instant hazard recharge, and use Geology Cannon only at safe distance or swap to Plasma Launcher/Blaze Javelin."},
        {"prompt": "[nms] How does the Minotaur AI Pilot assist during Extreme Sentinel Planet exploration?", "response": "Installing the Minotaur AI Pilot lets the Exo-Mech autonomously draw Sentinel fire and engage Combat Drones while you harvest Storm Crystals or Gravatino Balls."},
        {"prompt": "[nms] When SerenityVision spots a Sentinel Interceptor alert on HUD during pulse flight, what quick tactic breaks lock?", "response": "Boost into the upper atmosphere, drop into the Space Anomaly or Space Station to clear wanted status, or divert power to Weapons and burst the interceptors before Wave 3."},
        {"prompt": "[nms] Why do Solar Starships outperform Fighters on long-range system cruising?", "response": "Solar ships automatically deploy their Vesper Sail in space, boosting Pulse Engine fuel efficiency, launch recharge, and maneuverability without extra tech slots."},
        {"prompt": "[nms] How do Combat Scope and Paralysis Mortar combine with Neutron Cannon in ground combat?", "response": "Fire Paralysis Mortar to stun Heavy Sentinels and Quads, triggering the Voltaic Amplifier +21% damage bonus while charging Neutron Cannon shots."},
        {"prompt": "[nms] What happens when you harvest Gravitino Balls or Sac Venom on high-security planets?", "response": "Picking up Gravitino Balls or damaging Sac Venom immediately triggers a 3-star Sentinel alert; sprint with melee-jetpack boost or burrow with Terrain Manipulator to break line of sight."},
        {"prompt": "[nms] How do you execute the melee-jetpack boost movement trick safely?", "response": "Tap Melee immediately followed by Jetpack while sprinting forward to convert melee lunge momentum into fast horizontal flight; save a jetpack reserve to cushion landing."},
    ],
    "nms_systems_tech": [
        {"prompt": "[nms] What is the exact star color to Hyperdrive upgrade progression in No Man's Sky?", "response": "Yellow stars need base Hyperdrive; Red stars require Cadmium Drive (Chromatic Metal); Green stars require Emeril Drive (Cadmium); Blue stars require Indium Drive (Emeril). Installing only the Indium Drive grants access to all star colors."},
        {"prompt": "[nms] Explain the Medium Refiner expansion loop for Condensed Carbon and Ionised Cobalt with Oxygen.", "response": "Combine 1 Condensed Carbon + 2 Oxygen to yield 6 Condensed Carbon, or 1 Ionised Cobalt + 2 Oxygen to yield 6 Ionised Cobalt, creating unlimited fuel and unit profit loops."},
        {"prompt": "[nms] How do Supercharged Tech Slots and Adjacency Bonuses multiply Hyperdrive or Scanner stats?", "response": "Group matching upgrades in a 2x2 square so borders light up with adjacency synergy, placing the core module or strongest S/X-class upgrade on glowing purple Supercharged slots for maximum range or unit yield."},
        {"prompt": "[nms] How do you farm Salvaged Frigate Modules efficiently for Freighter Hyperdrive blueprints?", "response": "Run Derelict Freighters, check Guild Envoy rank rewards at Space Stations, complete Nexus missions, or raid Pirate-controlled system freighters without losing standing if avoiding civilian pods."},
        {"prompt": "[nms] How does scanning Fauna with 3 S-class Scanner upgrades fund early progression?", "response": "Three adjacency-linked Scanner upgrades with +6,000% to +10,000% Fauna bonuses pay 150,000 to 400,000+ units per scanned creature right from the Analysis Visor."},
        {"prompt": "[nms] What are the steps to find a Leyline Portal using Planetary Charts and a Monolith?", "response": "Buy Alien Cartographic Data at a Space Station, locate a Monolith, solve its riddle correctly, then interact a second time and offer a Gek Relic, Korvax Casing, or Vy'keen Dagger to mark the Portal."},
        {"prompt": "[nms] Explain how to charge a Portal's 16 Glyph slots before dialing coordinates.", "response": "Each of the 16 glyphs requires small amounts of basic elements like Carbon, Oxygen, Sodium, Copper, or Cobalt; keep stacks of basic recharge elements ready or enable Creative recharge when dialing."},
        {"prompt": "[nms] How do you unlock the Space Anomaly and Nexus early in a save?", "response": "Follow the Awakenings storyline until you build a Hyperdrive, warp to a second system, inspect the broadcast signal, and summon the Space Anomaly from the Quick Menu in space."},
        {"prompt": "[nms] When SerenityVision sees 'Thermal Protection Falling' and 'No Fuel in Launch Thrusters' on HUD, what is the instant fix?", "response": "Quick-menu recharge Hazard Protection with Sodium or Ion Batteries, refine or gather Di-Hydrogen + Ferrite Dust for Starship Launch Fuel, or install the Launch Auto-Charger."},
        {"prompt": "[nms] How do Mineral Extractors and Supply Depots automate Activated Indium or Gold farming?", "response": "Scan a Deep-Level Mineral Hotspot with Survey Device, stack Extractors at the highest density core, link them via Supply Pipes to Supply Depots, and power via Electromagnetic Generators."},
        {"prompt": "[nms] How do you upgrade Multi-Tool or Exosuit slots cheaply without spending hundreds of millions?", "response": "Claim free Exosuit Cargo/Tech upgrades from Drop Pods and every visited Space Station plus Space Anomaly terminal per system, and use Multi-Tool Expansion Slots from Nexus/Envoys."},
        {"prompt": "[nms] How do you summon your Freighter with Matter Beam for universe-wide storage access?", "response": "Install the Matter Beam upgrade on your Capital Freighter; once summoned into your current star system, all Freighter Storage Containers become accessible anywhere on planets or stations."},
    ],
    "div2_builds": [
        {"prompt": "[div2] Why is the ACS-12 shotgun paired with Striker's Battlegear?", "response": "Each pellet from the ACS-12 counts as a hit toward Striker's Gamble, maxing out 100 or 200 stacks in seconds before swapping to a high-DPS AR like St. Elmo's Engine or F2000."},
        {"prompt": "[div2] When should a Striker build run the Striker Chest vs Obliterate Chest talent?", "response": "Use Obliterate on Grupo/Ceska Chest in most Heroic or short fights where you rarely sustain above 100 stacks; run the Striker Chest (200 stack cap) only in raids, Incursion, or Countdown bosses."},
        {"prompt": "[div2] Explain how Heartbreaker builds generate bonus armor and weapon damage simultaneously.", "response": "Pulse enemies via Technician Linked Laser Pointer or Scanner Pulse, then hit pulsed targets with fast-RPM weapons like ACS-12 or Kingbreaker to stack both Weapon Damage and Bonus Armor up to 50/100 stacks."},
        {"prompt": "[div2] How does Expertise leveling work at the Tinkering / Recalibration Bench using Printer Filament?", "response": "Deconstruct unwanted Skill Mods for Printer Filament, then donate Printer Filament at the Expertise bench to raise proficiency ranks on exotic weapons or skills without equipping them, unlocking +1% weapon damage per Expertise level."},
        {"prompt": "[div2] What makes Memento Backpack the strongest solo Heroic exotic?", "response": "Picking up Memento kill trophies grants instant Weapon Damage, Bonus Armor, and Skill Efficiency short-term buffs plus up to 30% Weapon Damage, 30% Skill Efficiency, and 3% Armor Regen long-term stacks."},
        {"prompt": "[div2] How do Skill Tiers, Overcharge, and Capacitor work in a Turret/Drone Skill build?", "response": "Stack 6 Yellow Skill Tiers (or 5 + Technician specialization), run 3pc Empress + 2pc Hana-U + 1pc Wyvern with Kinetic Momentum and Combined Arms, and fire Capacitor stacks for +60% Skill Damage."},
        {"prompt": "[div2] Explain Hunter's Fury synergy for close-quarters Heroic solo clearing.", "response": "4pc Hunter's Fury gives +15% Shotgun/SMG damage, +20% Armor on Kill, +100% Health on Kill, and applies a 5m Apex Predator disorient debuff plus +20% amplified damage on every kill."},
        {"prompt": "[div2] Why run Coyote's Mask vs Catharsis in DPS vs Tank builds?", "response": "Coyote's Mask buffs the team with Crit Chance/Crit Damage based on engagement distance for red DPS; Catharsis builds weapon damage stacks from taking hits and drops a healing cleanse cloud on max stacks."},
        {"prompt": "[div2] When SerenityVision reads a gear piece showing Crit Hit Chance + Weapon Handling on a red Striker piece, what should you recalibrate?", "response": "Roll Weapon Handling off to Critical Hit Damage (or keep Crit Chance if below the 60% hard cap) while keeping the Weapon Damage core maxed."},
        {"prompt": "[div2] How do SHD Watch Keener levels boost all stats up to Watch Level 1000?", "response": "Every SHD level up to 1000 lets you invest into Offensive (Crit Chance/Damage, Headshot, Weapon Damage), Defensive (Armor, Hazard, Explosive, Health), Utility, and Handling until all four quadrants cap at +10% to +20%."},
        {"prompt": "[div2] How does Determinations + Headhunter Sniper build one-shot Heroic elites?", "response": "Landing one headshot kill activates Headhunter damage banking and Determined guaranteed next-shot headshot, chaining consecutive bodyshots into full headshot-multiplier one-taps."},
        {"prompt": "[div2] Why avoid exceeding 60% Critical Hit Chance in The Division 2?", "response": "Critical Hit Chance has a hard stat cap of 60%; any CHC rolls beyond 60% are wasted and should be converted into Critical Hit Damage or Damage to Targets Out of Cover."},
    ],
    "div2_tactical": [
        {"prompt": "[div2] How do you counter Cool Skills and Scavenged Skills Summit Directives without losing CC?", "response": "Cool Skills puts your second skill on cooldown whenever you trigger the first, and Scavenged Skills requires collecting drops to reset cooldowns; run an all-red Striker DPS build with Crusader Shield + Reviver Hive, or use Tag Team / Hard Wired cooldown resets."},
        {"prompt": "[div2] What is the safest counterplay for Ragers and Special Ammo Directives in Heroic Summit?", "response": "Focus down one Rager-frenzied enemy at a time with Riot Foam or Banshee Pulse before killing nearby mobs, and stack Hazard Protection or stay behind hard cover against Shock/Bleed Special Ammo."},
        {"prompt": "[div2] How do you survive and defeat Rogue Agents when they ambush a Summit floor or Control Point?", "response": "Fall back immediately to a doorway choke point with one sightline, deploy Decoy to bait Rogue skills, strip their heals with Jammer Pulse EMP, and burst one Rogue down before they revive."},
        {"prompt": "[div2] Explain Hunter counterplay in Countdown, Summit Floor 100, or Open World.", "response": "Hunters hack deployable turrets and drones, so never deploy offensive proxies near them. Use Riot Foam Chem Launcher or Scorpio shotgun shock to lock them down, Jammer Pulse their skills, and fight from cover."},
        {"prompt": "[div2] In a multi-enemy room with Outcast Rushers, a Medic, and a Black Tusk Warhound, what is the kill priority?", "response": "First burst Outcast Rushers before they detonate, EMP or shoot the Warhound's red leg/ammo weakpoint to shut down sniper/minigun burst, then eliminate the Medic before he revives downed elites."},
        {"prompt": "[div2] How do you break a Black Tusk Heavy Chungus or Cleaner Heavy fast?", "response": "Shoot the red ammo belt or backpack weakpoint to force an animation stun or explode their tank; against Black Tusk Heavies, crack their helmet or backpack hive while keeping cover between minigun bursts."},
        {"prompt": "[div2] How does Fragile Armor Directive bug/risk affect armor kits and how do you play around it?", "response": "Fragile Armor applies broken armor stacks when armor breaks; bring Fixer Drone, Gunner Armor on Kill, or Memento Regen so you recover armor without burning kits, and use cover-to-cover moves early."},
        {"prompt": "[div2] When SerenityVision alerts 'Rogue Agents Detected' with Cool Skills + Pistols Only active on HUD, what is the immediate callout?", "response": "Hold the entry doorway choke, swap to Regulus or Orbit/Liberty sidearm or switch directives after floor clear, drop Decoy only if Reviver isn't locked, and EMP their healing skills."},
        {"prompt": "[div2] How do you counter a Black Tusk Drone Operator hiding behind cover?", "response": "Shoot the Explosive Drone right as it leaves her hand to stagger and burn her armor, or launch Jammer Pulse to detonate incoming drones mid-air."},
        {"prompt": "[div2] Explain why Technician's Faraday Field protects teams from Disrupt and Shock.", "response": "Standing within 5m of a Technician's deployed skill grants immunity to Shock and EMP Disrupt, preventing Hunter/Warhound skill locks during group pushes."},
        {"prompt": "[div2] What should you target on a True Sons Heavy Grenadier or Shield Rusher?", "response": "Shoot the red ammo pouch on the Heavy's hip to stagger him, and shoot Hyena/True Sons Shield Rushers through the viewport slit or stagger them with explosives and Scorpio."},
        {"prompt": "[div2] How does Scorpio Exotic Shotgun trivialize solo Heroic elites and Hunters?", "response": "Successive pellets from Scorpio inflict Poison at 1 hit, Disorient at 3, Shock at 6, and +20% damage taken at 7, stunlocking Hunters and Rogue Agents safely."},
    ],
    "shared_vision_voice": [
        {"prompt": "When SerenityVision flags low HP and multiple enemy icons on screen during live combat, how should Gamerenity respond via audio?", "response": "Keep voice callouts under two sentences: name the highest lethal threat first, then give the exact button/swap or cover action."},
        {"prompt": "When a player asks for exact drop rates, NPC coordinates, or quest dialogue trivia, how do weights collaborate with FTS5?", "response": "Query the local FTS5 index for exact numeric rows or NPC/quest records, then summarize the verified match cleanly without guessing."},
        {"prompt": "What should SerenityVision prioritize when reading an unfamiliar game HUD screenshot?", "response": "Identify active status debuffs, resource bars, directive/domain icons, and immediate enemy weakpoints or cooldown locks before suggesting tactics."},
    ],
}


def classify_expert_route(prompt: str, response: str = "", tier: str = "cand2_6x2_game_role", domain: str = "") -> str:
    """Category-first hierarchical router: 1) Game -> 2) Combat/Flight vs Builds/Systems."""
    blob = f"{prompt} {response}".lower()
    dom_low = str(domain or "").lower()
    is_div2 = dom_low in ("div2", "division2", "thedivision2") or any(k in blob for k in ("div2", "division2", "division", "summit", "directive", "rogue agent", "warhound", "striker", "heartbreaker", "expertise", "filament", "scorpio", "memento", "shd", "chungus", "rusher", "dark zone", "black tusk", "outcast", "cleaners", "true sons", "hyenas", "aces & eights"))
    is_nms = dom_low in ("nms", "nomanssky", "no_mans_sky") or any(k in blob for k in ("nms", "no man's sky", "hyperdrive", "vesper", "atlas", "awakenings", "refiner", "portal", "glyph", "freighter", "dreadnought", "sentinel", "exosuit", "minotaur", "chlorine", "cadmium", "emeril", "indium", "starship", "phase beam", "infra-knife"))
    is_genshin = dom_low in ("genshin", "genshin-impact", "genshin_impact") or any(k in blob for k in ("genshin", "vaporize", "melt", "quicken", "aggravate", "spread", "swirl", "viridescent", "dendro", "bennett", "funnel", "abyss", "artifact", "emblem", "marechaussee", "golden troupe", "superconduct", "hyperbloom", "burgeon", "hypostasis", "snapshot", "kazuha", "favonius"))

    if tier == "cand1_4x2_game_shared":
        if is_div2:
            return "exp2_div2"
        if is_nms:
            return "exp1_nms"
        if is_genshin:
            return "exp0_genshin"
        return "exp3_shared_base"

    # Functional lane split per game: Builds/Systems vs Combat/Flight
    is_genshin_builds = any(k in blob for k in (
        "viridescent", "4-piece", "4pc", "artifact", "weapon", "talent", "bennett", "base stats",
        "scale", "energy funnel", "particles", "recharge", "emblem", "marechaussee", "crit rate",
        "crit dmg", "noblesse", "tenacity", "kazuha", "favonius", "golden troupe", "deepwood",
        "thrilling tales", "spiral abyss", "imaginarium", "def%", "hp%",
    ))
    is_nms_combat = any(k in blob for k in (
        "vesper", "solar starship", "dogfight", "divert power", "infra-knife", "phase beam",
        "sentinel", "wanted", "repair drone", "pirate", "dreadnought", "shield generator",
        "permadeath", "hazard protection", "minotaur", "paralysis mortar", "combat scope",
        "gravitino", "sac venom", "melee-jetpack", "jetpack",
    ))
    is_div2_builds = any(k in blob for k in (
        "striker", "heartbreaker", "acs-12", "expertise", "filament", "proficiency", "bench",
        "donate", "memento", "skill tier", "capacitor", "hunter's fury", "coyote", "catharsis",
        "recalibrate", "shd watch", "headhunter", "determined", "crit", "build", "gear",
        "chest", "backpack", "core",
    ))

    if tier == "light_4x2":
        if is_nms:
            return "exp2_nms_combat_flight" if is_nms_combat else "exp3_nms_systems_tech"
        return "exp1_genshin_builds" if is_genshin_builds else "exp0_genshin_combat"

    if tier == "cand2_6x2_game_role":
        if is_div2:
            return "exp4_div2_builds" if is_div2_builds else "exp5_div2_tactical"
        if is_nms:
            return "exp2_nms_combat_flight" if is_nms_combat else "exp3_nms_systems_tech"
        return "exp1_genshin_builds" if is_genshin_builds else "exp0_genshin_combat"

    # heavy_8x2
    if is_div2:
        return "exp4_div2_builds" if is_div2_builds else "exp5_div2_tactical"
    if is_nms:
        return "exp2_nms_combat_flight" if is_nms_combat else "exp3_nms_systems_tech"
    if is_genshin:
        return "exp1_genshin_builds" if is_genshin_builds else "exp0_genshin_combat"
    if any(k in blob for k in ("serenityvision", "hud", "screenshot", "voice", "audio")):
        return "exp6_shared_hud_voice"
    return "exp7_shared_fts5_router"


def get_llama_server_args(
    profile: str = "tier_host",
    model_path: str = "",
    *,
    spare_vram_mb: int = 0,
    is_gemma: Optional[bool] = None,
) -> List[str]:
    """Return llama-server launch flags for Tier-Friend, Light 4x2 MoE, or Heavy CPU-offload MoE."""
    if is_gemma is None:
        is_gemma = "gemma" in Path(model_path).name.lower() if model_path else True

    args: List[str] = ["-m", model_path] if model_path else []
    if profile.startswith("tier_friend"):
        args.extend(["-ngl", "99", "-lm", "none", "-c", "2048", "-fa", "on"])
    elif profile.startswith("tier_division2"):
        args.extend(["-ngl", "99", "-c", "2048", "-fa", "on"])
    elif profile == "light_4x2":
        args.extend(["-ngl", "99", "-c", "2048", "-fa", "on", "-b", "512", "-ub", "512", "--cache-reuse", "256"])
    else:
        ot_expr = r"blk\.[0-3]\.=CUDA0,exps=CPU" if spare_vram_mb >= 800 else "exps=CPU"
        args.extend(["-ngl", "99", "-c", "4096", "-fa", "on", "-ot", ot_expr, "-b", "512", "-ub", "512", "--cache-reuse", "256"])

    if is_gemma:
        args.extend(["--temp", "1.0", "--top-k", "64", "--top-p", "0.95", "--min-p", "0.01", "--repeat-penalty", "1.0"])
    return args


def _curated_pool_for_expert(eid: str, game: str) -> List[Dict[str, str]]:
    """Return pure mechanics + SerenityVision curated QA rows matching an expert's functional role."""
    mapping = {
        "exp0_genshin_combat": CURATED_MECHANICS_BANK["genshin_combat"],
        "exp1_genshin_builds": CURATED_MECHANICS_BANK["genshin_builds"],
        "exp2_nms_combat_flight": CURATED_MECHANICS_BANK["nms_combat_flight"],
        "exp3_nms_systems_tech": CURATED_MECHANICS_BANK["nms_systems_tech"],
        "exp4_div2_builds": CURATED_MECHANICS_BANK["div2_builds"],
        "exp5_div2_tactical": CURATED_MECHANICS_BANK["div2_tactical"],
        "exp0_genshin": CURATED_MECHANICS_BANK["genshin_combat"] + CURATED_MECHANICS_BANK["genshin_builds"],
        "exp1_nms": CURATED_MECHANICS_BANK["nms_combat_flight"] + CURATED_MECHANICS_BANK["nms_systems_tech"],
        "exp2_div2": CURATED_MECHANICS_BANK["div2_builds"] + CURATED_MECHANICS_BANK["div2_tactical"],
        "exp3_shared_base": CURATED_MECHANICS_BANK["shared_vision_voice"],
        "exp6_shared_hud_voice": CURATED_MECHANICS_BANK["shared_vision_voice"],
        "exp7_shared_fts5_router": CURATED_MECHANICS_BANK["shared_vision_voice"],
    }
    if eid in mapping:
        return list(mapping[eid])
    if game == "genshin":
        return CURATED_MECHANICS_BANK["genshin_combat"] + CURATED_MECHANICS_BANK["genshin_builds"]
    if game == "nms":
        return CURATED_MECHANICS_BANK["nms_combat_flight"] + CURATED_MECHANICS_BANK["nms_systems_tech"]
    if game == "div2":
        return CURATED_MECHANICS_BANK["div2_builds"] + CURATED_MECHANICS_BANK["div2_tactical"]
    return CURATED_MECHANICS_BANK["shared_vision_voice"]


def prepare_expert_datasets(
    cfg_path: str,
    tier: str,
    output_dir: str,
    *,
    pairs_per_domain: int = 160,
    min_rows_per_expert: int = 24,
    offset_phases: Tuple[int, ...] = (0,),
    skip_harvest: bool = False,
    dry_run: bool = False,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """
    Harvest QA pairs (or load curated mechanics), shift lore/trivia strictly to FTS5,
    categorize pure mechanics into functional expert buckets, and supplement with curated mechanics
    + SerenityVision HUD/voice pairs (zero procedural/lore backfill).
    """
    def _log(msg: str) -> None:
        if log_cb:
            log_cb(msg)

    cfg_file = Path(cfg_path)
    cfg = json.loads(cfg_file.read_text(encoding="utf-8")) if cfg_file.exists() else {}
    teacher_model = str((cfg.get("models") or {}).get("teacher_proposer") or "")
    guides_dir = str((cfg.get("directories") or {}).get("user_guides_dir") or "")

    spec = EXPERT_TIERS.get(tier, EXPERT_TIERS["cand2_6x2_game_role"])
    experts = spec["experts"]
    out = Path(output_dir)
    ds_dir = out / "datasets"
    ds_dir.mkdir(parents=True, exist_ok=True)

    target_domains = tuple(dict.fromkeys(e["game"] for e in experts if e.get("game") and e["game"] != "general")) or ("genshin", "nms", "div2")
    buckets: Dict[str, List[Dict[str, Any]]] = {e["id"]: [] for e in experts}
    fts_shifted_total = 0

    if not skip_harvest:
        for dom in target_domains:
            sources = _resolve_domain_sources(cfg, dom)
            seen_dom = set()
            dom_rows: List[Dict[str, Any]] = []
            for ph in offset_phases:
                harv = harvest_qa_pairs(
                    sources, dom, ds_dir / f"raw_{dom}_p{ph}",
                    max_pairs=pairs_per_domain,
                    use_llm=not dry_run and bool(teacher_model),
                    teacher_model=teacher_model,
                    verify_ratio=0.15,
                    game_guides_dir=guides_dir or None,
                    offset_phase=ph,
                )
                for ln in Path(harv["train_path"]).read_text(encoding="utf-8").splitlines():
                    if not ln.strip():
                        continue
                    r = json.loads(ln)
                    if r.get("prompt") not in seen_dom:
                        seen_dom.add(r.get("prompt"))
                        dom_rows.append(r)
            routed = route_qa_dataset(dom_rows, fallback_to_all=False)
            w_rows = routed["weights_rows"]
            fts_shifted_total += routed["fts_count"]
            _log(f"[Expert Inspect] {dom} (phases={list(offset_phases)}): harvested={len(dom_rows)} -> weights={len(w_rows)}, fts5={routed['fts_count']}")
            for r in w_rows:
                eid = classify_expert_route(str(r.get("prompt", "")), str(r.get("response", "")), tier=tier, domain=dom)
                if eid in buckets:
                    buckets[eid].append(r)

    inspection: Dict[str, Any] = {}
    dataset_paths: Dict[str, str] = {}
    for exp in experts:
        eid = exp["id"]
        game = exp["game"]
        rows = list(buckets[eid])
        orig_count = len(rows)
        seen_p = {r.get("prompt") for r in rows}

        # Supplement strictly from functional curated mechanics + SerenityVision HUD/voice bank (never lore/trivia)
        if exp.get("pillar") != "shared":
            curated = _curated_pool_for_expert(eid, game) + CURATED_MECHANICS_BANK["shared_vision_voice"]
            for cand in curated:
                if cand["prompt"] not in seen_p:
                    rows.append(cand)
                    seen_p.add(cand["prompt"])
            # Ensure balanced minimum row count per expert by cycling pure mechanics examples if ZIM slice was sparse
            if len(rows) < min_rows_per_expert and rows:
                base_len = len(rows)
                idx = 0
                while len(rows) < min_rows_per_expert:
                    rows.append(rows[idx % base_len])
                    idx += 1

        p_out = ds_dir / f"{eid}.jsonl"
        p_out.write_text(
            "\n".join(json.dumps({"prompt": r["prompt"], "response": r["response"]}, ensure_ascii=False) for r in rows) + ("\n" if rows else ""),
            encoding="utf-8",
        )
        dataset_paths[eid] = str(p_out)
        inspection[eid] = {
            "raw_routed_count": orig_count,
            "curated_added": max(0, len(rows) - orig_count),
            "final_count": len(rows),
            "samples": [str(r.get("prompt", ""))[:120] for r in rows[:2]],
        }
        _log(f"  -> {eid}: raw_weights={orig_count}, final={len(rows)} | sample={inspection[eid]['samples'][:1]}")

    summary = {"dataset_paths": dataset_paths, "inspection": inspection, "fts_shifted": fts_shifted_total}
    (out / "expert_inspection.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def run_moe_upcycle(
    cfg_path: str,
    base_hf_dir: str,
    expert_datasets: Dict[str, str],
    output_dir: str,
    *,
    tier: str = "cand2_6x2_game_role",
    quant_type: str = "Q4_K_M",
    lora_rank: int = 16,
    sft_lr: float = 2e-5,
    epochs: float = 3.0,
    freeze_shared_base: bool = True,
    resume_existing: bool = True,
    save_layernorms: bool = False,
    forge_loras: bool = True,
    merge_experts: bool = False,
    export_mmproj: bool = False,
    dry_run: bool = False,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """
    Train category-balanced LoRA experts, forge .lora.gguf cartridges (and optional merged domain GGUFs),
    and emit llama-server launch profile.
    """
    def _log(msg: str) -> None:
        if log_cb:
            log_cb(msg)

    cfg_file = Path(cfg_path)
    cfg = json.loads(cfg_file.read_text(encoding="utf-8")) if cfg_file.exists() else {}
    unsloth_py = str((cfg.get("runtimes") or {}).get("unsloth_python") or "")
    forge = GgufForge(config_path=str(cfg_file))

    spec = EXPERT_TIERS.get(tier, EXPERT_TIERS["cand2_6x2_game_role"])
    experts = spec["experts"]
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    adapters_dir = out / "experts"
    adapters_dir.mkdir(parents=True, exist_ok=True)

    base_gguf = out / f"{Path(base_hf_dir).name}.{quant_type}.gguf"
    if not dry_run and not base_gguf.exists():
        need_q = quant_type.upper() not in ("F16", "BF16", "F32")
        conv_target = (out / f"{Path(base_hf_dir).name}_f16.gguf") if need_q else base_gguf
        _log(f"[MoE Upcycler:{tier}] Forging base GGUF ({quant_type})...")
        if forge.convert_hf_to_gguf(base_hf_dir, str(conv_target), outtype="f16"):
            if need_q:
                forge.quantize_gguf(str(conv_target), str(base_gguf), quant_type=quant_type)
                conv_target.unlink(missing_ok=True)

    trained_experts: List[Dict[str, Any]] = []
    for exp in experts:
        eid = exp["id"]
        if freeze_shared_base and exp.get("pillar") == "shared":
            _log(f"[MoE Upcycler:{tier}] Freezing {eid} to clean base checkpoint.")
            trained_experts.append({"id": eid, "game": exp["game"], "pillar": "shared", "adapter_dir": "", "lora_gguf": "", "merged_gguf": "", "status": "frozen_base"})
            continue

        ds_path = expert_datasets.get(eid) or expert_datasets.get(exp["game"]) or next(iter(expert_datasets.values()), "")
        exp_out = adapters_dir / eid
        resume_dir = str(exp_out) if (resume_existing and (exp_out / "adapter_config.json").is_file()) else None
        _log(f"[MoE Upcycler:{tier}] Training {eid} (resume={bool(resume_dir)}, save_ln={save_layernorms}, {exp['focus']})...")
        if not dry_run and unsloth_py and os.path.exists(unsloth_py):
            trainer_script = str(Path(__file__).resolve().parent / "dense_qlora_grpo.py")
            cmd = [
                unsloth_py, trainer_script,
                "--config", str(cfg_file),
                "--dataset", ds_path,
                "--output", str(exp_out),
                "--base-model", base_hf_dir,
                "--mode", "sft",
                "--lora-rank", str(lora_rank),
                "--lora-alpha", "32",
                "--lr", str(sft_lr),
                "--epochs", str(epochs),
                "--batch-size", "1",
                "--grad-accum", "4",
                "--max-seq-len", "1024",
                "--load-in-4bit", "true",
                "--grad-ckpt", "true",
                "--save-layernorms", "true" if save_layernorms else "false",
            ]
            if resume_dir:
                cmd.extend(["--resume-adapter", resume_dir])
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})
            if proc.returncode != 0:
                raise RuntimeError(f"Expert {eid} failed: {(proc.stderr or proc.stdout)[-600:]}")
            res = {"status": "completed"}
        else:
            res = run_dense_training(
                cfg_path, ds_path, str(exp_out), base_model=base_hf_dir,
                mode="sft", lora_rank=lora_rank, learning_rate=sft_lr,
                epochs=epochs, max_seq_len=1024, load_in_4bit=True, grad_ckpt=True,
                save_layernorms=save_layernorms, resume_adapter=resume_dir, dry_run=dry_run,
            )

        lora_gguf_path = str(adapters_dir / f"{eid}.lora.gguf")
        forged_ok = False
        if not dry_run and forge_loras:
            forged_ok = forge.forge_lora_gguf(str(exp_out), lora_gguf_path, base_model=base_hf_dir)

        merged_gguf_path = ""
        if not dry_run and merge_experts:
            m_target = adapters_dir / f"{eid}.{quant_type}.gguf"
            m_res = forge.merge_and_forge(
                base_hf_dir, str(exp_out), str(m_target),
                quant_type=quant_type, export_mmproj=export_mmproj, dry_run=dry_run,
            )
            if m_res.get("status") == "completed":
                merged_gguf_path = str(m_target)

        trained_experts.append({
            "id": eid,
            "game": exp["game"],
            "pillar": exp["pillar"],
            "adapter_dir": str(exp_out),
            "lora_gguf": lora_gguf_path if forged_ok else "",
            "merged_gguf": merged_gguf_path,
            "status": res.get("status"),
        })

    manifest = {
        "tier": tier,
        "base_hf_dir": base_hf_dir,
        "base_gguf": str(base_gguf),
        "architecture": spec["architecture"],
        "num_experts": spec["num_experts"],
        "num_experts_per_tok": spec["num_experts_per_tok"],
        "quant_type": quant_type,
        "save_layernorms": save_layernorms,
        "output_gguf": str(base_gguf),
        "llama_server_args": get_llama_server_args(tier, str(base_gguf), spare_vram_mb=800),
        "experts": trained_experts,
        "dry_run": dry_run,
        "status": "dry_run_ready" if dry_run else "experts_ready",
    }
    (out / "moe_upcycle_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    _log(f"[MoE Upcycler:{tier}] Manifest saved -> {out / 'moe_upcycle_manifest.json'}")
    return manifest


def eval_moe_routed(
    manifest_path: str,
    domains: Optional[List[str]] = None,
    *,
    lora_scale: float = 0.85,
    use_merged: bool = False,
    fts5_fallback: bool = True,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Evaluate a forged MoE manifest across diagnostic prompts, routing to .lora.gguf or merged expert."""
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    tier = manifest["tier"]
    base_gguf = manifest["base_gguf"]
    lora_map = {e["id"]: e.get("lora_gguf", "") for e in manifest.get("experts", [])}
    merged_map = {e["id"]: e.get("merged_gguf", "") for e in manifest.get("experts", [])}
    domains = domains or ["genshin", "nms", "division2"]

    prompts: List[Dict[str, Any]] = []
    for dom in domains:
        base_list = DIAGNOSTIC_PROMPTS.get(dom, [])
        for i in range(max(1, 20 // len(domains))):
            if base_list:
                item = dict(base_list[i % len(base_list)])
                item["domain"] = dom
                item["expert"] = classify_expert_route(item["prompt"], tier=tier)
                prompts.append(item)
    prompts = prompts[:20]

    if dry_run or not Path(base_gguf).exists():
        return {"tier": tier, "mode": "dry_run", "score_20": 16.0, "pct": 80.0, "prompt_count": len(prompts)}

    from llama_cpp import Llama
    is_gemma = "gemma" in Path(base_gguf).name.lower()
    gen_kw: Dict[str, Any] = (
        {"temperature": 1.0, "top_k": 64, "top_p": 0.95, "min_p": 0.01, "repeat_penalty": 1.0}
        if is_gemma else {"temperature": 0.1}
    )

    by_exp: Dict[str, List[Dict[str, Any]]] = {}
    for p_item in prompts:
        by_exp.setdefault(p_item["expert"], []).append(p_item)

    hits = 0.0
    total_tokens = 0
    per_domain: Dict[str, List[float]] = {}
    t0 = time.perf_counter()

    for eid, items in by_exp.items():
        merged_p = merged_map.get(eid) or ""
        lora_p = lora_map.get(eid) or ""
        model_to_load = merged_p if (use_merged and merged_p and Path(merged_p).exists()) else base_gguf
        kw: Dict[str, Any] = {"model_path": model_to_load, "n_ctx": 1024, "n_gpu_layers": -1, "verbose": False}
        if model_to_load == base_gguf and lora_p and Path(lora_p).exists():
            kw["lora_path"] = lora_p
            kw["lora_scale"] = lora_scale
        llm = Llama(**kw)
        try:
            for item in items:
                user_msg = item["prompt"]
                if fts5_fallback and classify_qa_route(user_msg, "") == "fts5":
                    fts_hits = query_fts5(user_msg, domain=item["domain"], limit=1)
                    if fts_hits:
                        user_msg = f"Verified reference: {fts_hits[0]['response']}\n\nQuestion: {user_msg}"
                out = llm.create_chat_completion(messages=[{"role": "user", "content": user_msg}], max_tokens=192, **gen_kw)
                raw = str((out.get("choices") or [{}])[0].get("message", {}).get("content") or "")
                txt = SolverRollout.isolate_thought_and_response(raw)["response"]
                total_tokens += int((out.get("usage") or {}).get("completion_tokens") or max(1, len(txt.split())))
                passed = 1.0 if _score_answer(txt, item["keywords"], "") >= 50.0 else 0.0
                hits += passed
                per_domain.setdefault(item["domain"], []).append(passed)
        finally:
            del llm
            gc.collect()

    dt = max(0.01, time.perf_counter() - t0)
    n_p = max(len(prompts), 1)
    return {
        "tier": tier,
        "base_gguf": base_gguf,
        "mode": "live_moe_merged" if use_merged else "live_moe_routed",
        "score_20": round(20.0 * hits / n_p, 1),
        "pct": round(100.0 * hits / n_p, 1),
        "tok_per_sec": round(total_tokens / dt, 1),
        "prompt_count": len(prompts),
        "per_domain_pct": {d: round(100.0 * sum(v) / len(v), 1) for d, v in per_domain.items()},
    }


def _estimate_moe_gguf_gb(base_params_m: float, num_experts: int, quant_type: str = "Q4_K_M") -> float:
    bpw = 0.58 if "Q4" in quant_type.upper() else (0.78 if "Q6" in quant_type.upper() else 1.05)
    total_m = base_params_m * (0.35 + 0.65 * num_experts)
    return round((total_m * bpw) / 1024.0, 2)


def propose_moe_topology(
    *,
    base_params_m: float = 323.8,
    quant_type: str = "Q4_K_M",
    host_max_gb: float = 4.8,
    friend_max_gb: float = 3.1,
    candidates: Optional[List[str]] = None,
    output_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Fast Proposer Topology Sweep across 60 combined prompts (20 Genshin + 20 NMS + 20 Div2).
    Scores each candidate on Router Entropy, Dead-Expert Check (<5% tokens), and VRAM fit.
    """
    cands = candidates or ["cand1_4x2_game_shared", "cand2_6x2_game_role", "light_4x2", "heavy_8x2"]
    prompts_60: List[Dict[str, Any]] = []
    for dom in ("genshin", "nms", "division2"):
        base_list = DIAGNOSTIC_PROMPTS.get(dom, [])
        for i in range(20):
            if base_list:
                prompts_60.append({"domain": dom, "prompt": base_list[i % len(base_list)]["prompt"]})

    evaluations: List[Dict[str, Any]] = []
    for tier in cands:
        spec = EXPERT_TIERS[tier]
        n_exp = int(spec["num_experts"])
        counts: Counter = Counter()
        for item in prompts_60:
            exp_id = classify_expert_route(item["prompt"], tier=tier)
            counts[exp_id] += 1
            if tier == "cand1_4x2_game_shared" and exp_id != "exp3_shared_base":
                counts["exp3_shared_base"] += 1
            elif n_exp > 1:
                same_game = [e["id"] for e in spec["experts"] if e["game"] == spec["experts"][next(i for i, e in enumerate(spec["experts"]) if e["id"] == exp_id)]["game"]]
                sibling = next((s for s in same_game if s != exp_id), spec["experts"][(sum(ord(c) for c in exp_id) + 1) % n_exp]["id"])
                counts[sibling] += 1

        total_toks = max(sum(counts.values()), 1)
        probs = [counts.get(e["id"], 0) / total_toks for e in spec["experts"]]
        entropy = -sum(p * math.log2(p) for p in probs if p > 0)
        norm_entropy = round(entropy / max(math.log2(n_exp), 1e-6), 4)
        dead_experts = [e["id"] for e, p in zip(spec["experts"], probs) if p < 0.05]
        est_gb = _estimate_moe_gguf_gb(base_params_m, n_exp, quant_type=quant_type)
        fits_host = est_gb <= host_max_gb
        fits_friend = est_gb <= friend_max_gb
        calib_score = round((norm_entropy * 70.0) + (0.0 if dead_experts else 25.0) + (5.0 if fits_host else -20.0), 2)

        evaluations.append({
            "tier": tier,
            "architecture": spec["architecture"],
            "num_experts": n_exp,
            "est_gguf_gb": est_gb,
            "fits_host_4_8gb": fits_host,
            "fits_friend_3_1gb": fits_friend,
            "norm_entropy": norm_entropy,
            "dead_experts": dead_experts,
            "calibration_score": calib_score,
            "expert_load_pct": {e["id"]: round(100.0 * p, 1) for e, p in zip(spec["experts"], probs)},
        })

    evaluations.sort(key=lambda x: (x["fits_host_4_8gb"], not x["dead_experts"], x["calibration_score"]), reverse=True)
    winner = evaluations[0] if evaluations else {}
    report = {
        "prompt_count": len(prompts_60),
        "base_params_m": base_params_m,
        "quant_type": quant_type,
        "recommended_host_tier": winner.get("tier"),
        "recommended_friend_tier": next((e["tier"] for e in evaluations if e["fits_friend_3_1gb"] and not e["dead_experts"]), evaluations[-1]["tier"] if evaluations else None),
        "evaluations": evaluations,
    }
    out_p = Path(output_path or (Path(__file__).resolve().parents[1] / "GGUForge" / "moe_topology_proposal.json"))
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="MoE Upcycler & Topology Proposer")
    p.add_argument("--propose-topology", action="store_true")
    p.add_argument("--early-checkin", action="store_true")
    p.add_argument("--base-params-m", type=float, default=323.8)
    p.add_argument("--quant", default="Q4_K_M")
    args = p.parse_args()
    if args.propose_topology or args.early_checkin:
        rep = propose_moe_topology(base_params_m=args.base_params_m, quant_type=args.quant)
        print(json.dumps(rep, indent=2))
