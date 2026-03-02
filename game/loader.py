"""
Load a Scenario from a YAML (or JSON) file.

YAML is the preferred authoring format. JSON is supported transparently
based on file extension.
"""
import json
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from npc.core import (
    NPC, Disposition, CharacterState,
    TraitProfile, PersonalityTrait,
    DialoguePolicy, Alibi, Relationship, KnowledgeItem,
)
from world.core import Location, Item, SceneDetail, AccessLevel, Exit
from game.state import Scenario, MysteryRecord


# ── Public API ─────────────────────────────────────────────────────────────────

def load_scenario(path: str | Path) -> Scenario:
    path = Path(path)
    raw = path.read_text(encoding="utf-8")
    data: dict = json.loads(raw) if path.suffix == ".json" else yaml.safe_load(raw)
    return _scenario(data)


# ── Top-level ──────────────────────────────────────────────────────────────────

def _scenario(d: dict) -> Scenario:
    return Scenario(
        scenario_id=d["scenario_id"],
        title=d["title"],
        setting=d["setting"],
        start_location_id=d["start_location_id"],
        start_time=_dt(d["start_time"]),
        npc_start_locations=dict(d.get("npc_start_locations", {})),
        mystery=_mystery(d["mystery"]),
        npcs={nid: _npc(nid, nd) for nid, nd in d.get("npcs", {}).items()},
        locations={lid: _location(lid, ld) for lid, ld in d.get("locations", {}).items()},
        items={iid: _item(iid, id_) for iid, id_ in d.get("items", {}).items()},
        clock_style=d.get("clock_style", "12h"),
    )


def _mystery(d: dict) -> MysteryRecord:
    return MysteryRecord(
        victim_id=d["victim_id"],
        killer_id=d["killer_id"],
        method=d["method"],
        location_id=d["location_id"],
        time_of_murder=_dt(d["time_of_murder"]),
        motive=d["motive"],
        true_timeline=list(d.get("true_timeline", [])),
    )


# ── NPC ────────────────────────────────────────────────────────────────────────

def _npc(npc_id: str, d: dict) -> NPC:
    return NPC(
        npc_id=npc_id,
        name=d["name"],
        role=d["role"],
        dob=_dt(d["dob"]),
        occupation=d["occupation"],
        disposition=Disposition(d["disposition"]),
        state=CharacterState(d.get("state", "alive")),
        trait_profile=_trait_profile(d.get("traits", [])),
        description=d.get("description", ""),
        appearance=d.get("appearance", ""),
        speech_style=d.get("speech_style", ""),
        voice_notes=list(d.get("voice_notes", [])),
        catchphrases=list(d.get("catchphrases", [])),
        alibi=_alibi(d["alibi"]) if "alibi" in d else None,
        carried_items=list(d.get("carried_items", [])),
        relationships={
            tid: _relationship(tid, rd)
            for tid, rd in d.get("relationships", {}).items()
        },
        goals=list(d.get("goals", [])),
        fears=list(d.get("fears", [])),
        values=list(d.get("values", [])),
        dialogue_policy=_dialogue_policy(d.get("dialogue_policy", {})),
        knowledge={
            fid: _knowledge_item(fid, kd)
            for fid, kd in d.get("knowledge", {}).items()
        },
        secrets=list(d.get("secrets", [])),
        lies_to_maintain=list(d.get("lies_to_maintain", [])),
    )


def _trait_profile(traits: list) -> TraitProfile:
    parsed = [PersonalityTrait(t["trait"]) for t in traits]
    intensity = {PersonalityTrait(t["trait"]): float(t.get("intensity", 0.5)) for t in traits}
    return TraitProfile(traits=parsed, intensity=intensity)


def _dialogue_policy(d: dict) -> DialoguePolicy:
    return DialoguePolicy(
        do=list(d.get("do", [])),
        dont=list(d.get("dont", [])),
        refusal_style=d.get("refusal_style", "Polite and evasive."),
        safe_topics=list(d.get("safe_topics", [])),
        taboo_topics=list(d.get("taboo_topics", [])),
        truthfulness=d.get("truthfulness", "selective"),
    )


def _alibi(d: dict) -> Alibi:
    window = d["claimed_time_window"]
    return Alibi(
        claimed_location_id=d["claimed_location_id"],
        claimed_time_window=(_dt(window[0]), _dt(window[1])),
        corroborated_by=list(d.get("corroborated_by", [])),
        verified=bool(d.get("verified", False)),
        contradictions=list(d.get("contradictions", [])),
    )


def _relationship(target_id: str, d: dict) -> Relationship:
    return Relationship(
        target_id=target_id,
        relationship_type=d["relationship_type"],
        sentiment=float(d.get("sentiment", 0.0)),
        secrets=list(d.get("secrets", [])),
    )


def _knowledge_item(fact_id: str, d: dict) -> KnowledgeItem:
    return KnowledgeItem(
        fact_id=fact_id,
        description=d["description"],
        tags=list(d.get("tags", [])),
        evidence_refs=list(d.get("evidence_refs", [])),
        revealed=bool(d.get("revealed", False)),
        trigger_conditions=list(d.get("trigger_conditions", [])),
    )


# ── Location ───────────────────────────────────────────────────────────────────

def _location(location_id: str, d: dict) -> Location:
    return Location(
        location_id=location_id,
        name=d["name"],
        description=d["description"],
        atmosphere=d.get("atmosphere", ""),
        sensory_details=list(d.get("sensory_details", [])),
        access=AccessLevel(d.get("access", "public")),
        exits=[_exit(e) for e in d.get("exits", [])],
        scene_details={
            did: _scene_detail(did, sd)
            for did, sd in d.get("scene_details", {}).items()
        },
        items=list(d.get("items", [])),
        known_to=list(d.get("known_to", [])),
        narrative_notes=list(d.get("narrative_notes", [])),
    )


def _exit(d: dict) -> Exit:
    return Exit(
        direction=d["direction"],
        destination_id=d["destination_id"],
        description=d.get("description", ""),
        locked=bool(d.get("locked", False)),
        key_id=d.get("key_id"),
    )


def _scene_detail(detail_id: str, d: dict) -> SceneDetail:
    return SceneDetail(
        detail_id=detail_id,
        description=d["description"],
        tags=list(d.get("tags", [])),
        entity_refs=list(d.get("entity_refs", [])),
        discovered=bool(d.get("discovered", False)),
        trigger_conditions=list(d.get("trigger_conditions", [])),
    )


# ── Item ───────────────────────────────────────────────────────────────────────

def _item(item_id: str, d: dict) -> Item:
    return Item(
        item_id=item_id,
        name=d["name"],
        description=d["description"],
        location_id=d.get("location_id"),
        holder_id=d.get("holder_id"),
        portable=bool(d.get("portable", True)),
        concealed=bool(d.get("concealed", False)),
        tags=list(d.get("tags", [])),
        appearance=d.get("appearance", ""),
        narrative_notes=list(d.get("narrative_notes", [])),
        trigger_conditions=list(d.get("trigger_conditions", [])),
    )


# ── Helpers ────────────────────────────────────────────────────────────────────

def _dt(value: Any) -> datetime:
    """Parse a datetime from an ISO string or a date-only string."""
    if isinstance(value, datetime):
        return value
    s = str(value)
    # date-only: "1865-09-22"
    if len(s) == 10:
        return datetime.fromisoformat(s + "T00:00:00")
    return datetime.fromisoformat(s)
