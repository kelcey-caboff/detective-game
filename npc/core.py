from dataclasses import dataclass, field
from typing import List, Dict, Optional, Tuple, Any, Literal
from enum import Enum
from datetime import datetime, timedelta
import json


class Disposition(Enum):
    FRIENDLY = "friendly"
    NEUTRAL = "neutral"
    HOSTILE = "hostile"
    NERVOUS = "nervous"
    DEFENSIVE = "defensive"


class CharacterState(Enum):
    ALIVE = "alive"
    DEAD = "dead"
    UNCONSCIOUS = "unconscious"
    ASLEEP = "asleep"
    INCAPACITATED = "incapacitated"  # injured, bound, sedated, etc.
    MISSING = "missing"              # whereabouts unknown within the fiction


class PersonalityTrait(Enum):
    ANALYTICAL = "analytical"
    IMPULSIVE = "impulsive"
    METICULOUS = "meticulous"
    DISORGANISED = "disorganised"
    EMPATHETIC = "empathetic"
    CALLOUS = "callous"
    CHARMING = "charming"
    AWKWARD = "awkward"
    SARCASTIC = "sarcastic"
    HUMOROUS = "humorous"
    STOIC = "stoic"
    ANXIOUS = "anxious"
    PARANOID = "paranoid"
    ARROGANT = "arrogant"
    MODEST = "modest"
    SECRETIVE = "secretive"
    BLUNT = "blunt"
    DIPLOMATIC = "diplomatic"
    HONOURABLE = "honourable"
    DECEITFUL = "deceitful"
    VINDICTIVE = "vindictive"
    LOYAL = "loyal"
    GREEDY = "greedy"
    ROMANTIC = "romantic"
    RATIONAL = "rational"
    SUPERSTITIOUS = "superstitious"
    AUTHORITY_RESPECTING = "authority_respecting"
    AUTHORITY_REBELLIOUS = "authority_rebellious"


@dataclass
class TraitProfile:
    """A structured trait set, optionally with per-trait intensity.

    Intensity is 0.0–1.0 and is intended for prompt conditioning, not gameplay maths.
    """

    traits: List[PersonalityTrait] = field(default_factory=list)
    intensity: Dict[PersonalityTrait, float] = field(default_factory=dict)


@dataclass
class DialoguePolicy:
    """Rules of engagement for the NPC's dialogue.

    Intended for LLM prompting: what the NPC will/won't do, and how to behave.
    """

    do: List[str] = field(default_factory=list)           # e.g. ["answer briefly", "ask follow-up questions"]
    dont: List[str] = field(default_factory=list)         # e.g. ["reveal killer", "break character"]
    refusal_style: str = "Polite and evasive."
    safe_topics: List[str] = field(default_factory=list)
    taboo_topics: List[str] = field(default_factory=list)
    truthfulness: Literal["truthful", "selective", "deceptive"] = "selective"


@dataclass
class Alibi:
    claimed_location_id: str   # references Location.location_id
    claimed_time_window: Tuple[datetime, datetime]
    corroborated_by: List[str] = field(default_factory=list)
    verified: bool = False
    contradictions: List[str] = field(default_factory=list)


@dataclass
class Relationship:
    target_id: str
    relationship_type: str  # e.g. spouse, rival, colleague
    sentiment: float        # -1.0 (hates) to +1.0 (loves)
    secrets: List[str] = field(default_factory=list)


@dataclass
class KnowledgeItem:
    fact_id: str
    description: str
    tags: List[str] = field(default_factory=list)          # retrieval facets
    evidence_refs: List[str] = field(default_factory=list) # location_ids, clue_ids, item_ids, npc_ids
    revealed: bool = False
    trigger_conditions: List[str] = field(default_factory=list)


@dataclass
class NPC:
    npc_id: str
    name: str
    role: str                      # e.g. Butler, Heiress, Inspector
    dob: datetime
    occupation: str

    # Vital status & personality
    disposition: Disposition
    state: CharacterState = CharacterState.ALIVE
    trait_profile: TraitProfile = field(default_factory=TraitProfile)

    # Narrative presentation
    description: str = ""
    appearance: str = ""
    speech_style: str = ""         # clipped, verbose, evasive, etc.
    voice_notes: List[str] = field(default_factory=list)   # e.g. ["rarely uses contractions", "talks in nautical metaphors"]
    catchphrases: List[str] = field(default_factory=list)  # optional

    alibi: Optional[Alibi] = None
    carried_items: List[str] = field(default_factory=list)   # item_ids currently on their person
    relationships: Dict[str, Relationship] = field(default_factory=dict)

    # Motivations & boundaries (promptable)
    goals: List[str] = field(default_factory=list)         # what they want right now
    fears: List[str] = field(default_factory=list)
    values: List[str] = field(default_factory=list)

    # How they handle sensitive/forbidden info within the fiction
    dialogue_policy: DialoguePolicy = field(default_factory=DialoguePolicy)

    # Information system
    knowledge: Dict[str, KnowledgeItem] = field(default_factory=dict)
    secrets: List[str] = field(default_factory=list)
    lies_to_maintain: List[str] = field(default_factory=list)  # statements they will try to keep consistent

    def to_prompt_packet(self) -> Dict[str, Any]:
        """Return a compact, LLM-friendly representation.

        This is intended to be passed to RAG/MCP tools as structured context.
        """

        def trait_to_dict(t: PersonalityTrait) -> Dict[str, Any]:
            return {
                "trait": t.value,
                "intensity": float(self.trait_profile.intensity.get(t, 0.5)),
            }

        return {
            "npc_id": self.npc_id,
            "name": self.name,
            "role": self.role,
            "dob": self.dob.isoformat(),
            "occupation": self.occupation,
            "disposition": self.disposition.value,
            "state": self.state.value,
            "traits": [trait_to_dict(t) for t in self.trait_profile.traits],
            "description": self.description,
            "appearance": self.appearance,
            "speech_style": self.speech_style,
            "voice_notes": list(self.voice_notes),
            "catchphrases": list(self.catchphrases),
            "carried_items": list(self.carried_items),
            "alibi": None if self.alibi is None else {
                "claimed_location_id": self.alibi.claimed_location_id,
                "claimed_time_window": [
                    self.alibi.claimed_time_window[0].isoformat(),
                    self.alibi.claimed_time_window[1].isoformat(),
                ],
                "corroborated_by": list(self.alibi.corroborated_by),
                "verified": bool(self.alibi.verified),
                "contradictions": list(self.alibi.contradictions),
            },
            "relationships": {
                k: {
                    "target_id": v.target_id,
                    "relationship_type": v.relationship_type,
                    "sentiment": float(v.sentiment),
                    "secrets": list(v.secrets),
                }
                for k, v in self.relationships.items()
            },
            "goals": list(self.goals),
            "fears": list(self.fears),
            "values": list(self.values),
            "dialogue_policy": {
                "do": list(self.dialogue_policy.do),
                "dont": list(self.dialogue_policy.dont),
                "refusal_style": self.dialogue_policy.refusal_style,
                "safe_topics": list(self.dialogue_policy.safe_topics),
                "taboo_topics": list(self.dialogue_policy.taboo_topics),
                "truthfulness": self.dialogue_policy.truthfulness,
            },
            "knowledge": {
                fid: {
                    "fact_id": item.fact_id,
                    "description": item.description,
                    "tags": list(item.tags),
                    "evidence_refs": list(item.evidence_refs),
                    "revealed": bool(item.revealed),
                    "trigger_conditions": list(item.trigger_conditions),
                }
                for fid, item in self.knowledge.items()
            },
            "secrets": list(self.secrets),
            "lies_to_maintain": list(self.lies_to_maintain),
        }

    def age(self, now: datetime) -> int:
        td = now - self.dob
        return int(td.days / 365.2425)

