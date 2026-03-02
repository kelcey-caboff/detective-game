from dataclasses import dataclass, field
from typing import List, Dict, Optional, Any
from enum import Enum
import json


class AccessLevel(Enum):
    PUBLIC = "public"
    RESTRICTED = "restricted"  # requires invitation or permission
    LOCKED = "locked"          # physically locked; requires a key
    SECRET = "secret"          # existence not common knowledge


@dataclass
class Exit:
    """A navigable connection from this location to another.

    'direction' is intentionally a free string so authors can write
    natural exits ("through the oak door", "down the servants' stairs")
    alongside compass directions.
    """

    direction: str           # e.g. "north", "through the oak door"
    destination_id: str      # location_id of the target room
    description: str = ""    # flavour text shown to the player
    locked: bool = False
    key_id: Optional[str] = None  # item_id required to unlock, if any


@dataclass
class SceneDetail:
    """A non-portable, discoverable observation anchored to a location.

    Represents things the player perceives in situ — scratches, smells,
    stains, open windows — rather than objects they can carry.
    Mirrors KnowledgeItem in spirit; trigger_conditions follow the same convention.
    """

    detail_id: str
    description: str
    tags: List[str] = field(default_factory=list)
    entity_refs: List[str] = field(default_factory=list)  # npc_ids, item_ids, other location_ids
    discovered: bool = False
    trigger_conditions: List[str] = field(default_factory=list)  # e.g. "player_examines:orchid_pot"


@dataclass
class Location:
    location_id: str
    name: str
    description: str              # prose description shown to the player

    # LLM flavour — feeds the scene-setter prompt
    atmosphere: str = ""          # mood summary, e.g. "dim and humid, smelling of earth and decay"
    sensory_details: List[str] = field(default_factory=list)  # individual sensory beats

    access: AccessLevel = AccessLevel.PUBLIC
    exits: List[Exit] = field(default_factory=list)

    # Scene details & portable items present at this location
    scene_details: Dict[str, SceneDetail] = field(default_factory=dict)
    items: List[str] = field(default_factory=list)   # item_ids

    # Narrative metadata for the LLM
    known_to: List[str] = field(default_factory=list)        # npc_ids aware this location exists
    narrative_notes: List[str] = field(default_factory=list) # e.g. "gas lamps flicker when the boiler fires"

    def to_prompt_packet(self) -> Dict[str, Any]:
        """Return a compact, LLM-friendly representation."""
        return {
            "location_id": self.location_id,
            "name": self.name,
            "description": self.description,
            "atmosphere": self.atmosphere,
            "sensory_details": list(self.sensory_details),
            "access": self.access.value,
            "exits": [
                {
                    "direction": e.direction,
                    "destination_id": e.destination_id,
                    "description": e.description,
                    "locked": bool(e.locked),
                    "key_id": e.key_id,
                }
                for e in self.exits
            ],
            "scene_details": {
                did: {
                    "detail_id": c.detail_id,
                    "description": c.description,
                    "tags": list(c.tags),
                    "entity_refs": list(c.entity_refs),
                    "discovered": bool(c.discovered),
                    "trigger_conditions": list(c.trigger_conditions),
                }
                for did, c in self.scene_details.items()
            },
            "items": list(self.items),
            "known_to": list(self.known_to),
            "narrative_notes": list(self.narrative_notes),
        }


@dataclass
class Item:
    item_id: str
    name: str
    description: str

    # Where it is right now — mutually exclusive; both None means not yet placed
    location_id: Optional[str] = None   # references Location.location_id
    holder_id: Optional[str] = None     # references NPC.npc_id (or player)

    # Physical properties
    portable: bool = True
    concealed: bool = False             # hidden from casual observation

    # Classification for retrieval and game logic
    tags: List[str] = field(default_factory=list)   # e.g. ["weapon", "poison", "document", "key"]

    # LLM / narrative
    appearance: str = ""                # detail shown when the player examines the item
    narrative_notes: List[str] = field(default_factory=list)

    # Discovery / interaction — same trigger_conditions convention as SceneDetail and KnowledgeItem
    trigger_conditions: List[str] = field(default_factory=list)

    def to_prompt_packet(self) -> Dict[str, Any]:
        """Return a compact, LLM-friendly representation."""
        return {
            "item_id": self.item_id,
            "name": self.name,
            "description": self.description,
            "location_id": self.location_id,
            "holder_id": self.holder_id,
            "portable": bool(self.portable),
            "concealed": bool(self.concealed),
            "tags": list(self.tags),
            "appearance": self.appearance,
            "narrative_notes": list(self.narrative_notes),
            "trigger_conditions": list(self.trigger_conditions),
        }

