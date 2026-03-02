from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Literal
from datetime import datetime
import uuid

from npc.core import NPC, CharacterState, Disposition
from world.core import Location, Item


def format_clock(dt: datetime, style: str = "12h") -> str:
    """Format an in-game datetime for LLM prompt packets.

    style "24h" → "22:35"
    style "12h" → "10:35 PM"
    Set clock_style on the Scenario to match the setting's era and culture.
    """
    if style == "24h":
        return dt.strftime("%H:%M")
    hour = dt.hour % 12 or 12
    period = "AM" if dt.hour < 12 else "PM"
    return f"{hour}:{dt.minute:02d} {period}"


@dataclass
class MysteryRecord:
    """Sealed truth of the mystery.

    Never serialised into a prompt packet or exposed via MCP.
    The action layer checks accusations against this.
    """

    victim_id: str
    killer_id: str
    method: str              # e.g. "arsenic introduced into the brandy decanter"
    location_id: str         # where the murder actually occurred
    time_of_murder: datetime
    motive: str
    true_timeline: List[str] = field(default_factory=list)  # ordered factual account


@dataclass
class Scenario:
    """Complete, immutable scenario definition.

    Loaded once at game start; never mutated during play.
    All mutable state lives in GameState.
    """

    scenario_id: str
    title: str
    setting: str                          # flavour, e.g. "An English country house, October 1894"

    npcs: Dict[str, NPC]                  # keyed by npc_id
    locations: Dict[str, Location]        # keyed by location_id
    items: Dict[str, Item]                # keyed by item_id

    start_location_id: str               # where the player begins
    start_time: datetime                 # in-game clock at game start

    npc_start_locations: Dict[str, str]  # npc_id → location_id at game start

    mystery: MysteryRecord
    clock_style: str = "12h"  # "12h" or "24h"; controls format_clock output


@dataclass
class ConversationTurn:
    role: Literal["player", "npc"]
    content: str
    timestamp: datetime                  # in-game clock at time of exchange


@dataclass
class GameState:
    """Mutable snapshot of a single playthrough.

    Scenario data is the immutable source of truth for definitions.
    Everything that changes during play lives here.
    Accessor methods handle the fallback to scenario defaults cleanly.
    """

    scenario: Scenario
    clock: datetime

    # Player
    player_location_id: str
    player_inventory: List[str] = field(default_factory=list)   # item_ids

    # Dynamic entity state — override scenario defaults as the game progresses
    npc_states: Dict[str, CharacterState] = field(default_factory=dict)
    npc_dispositions: Dict[str, Disposition] = field(default_factory=dict)
    npc_locations: Dict[str, str] = field(default_factory=dict)            # npc_id → location_id
    item_locations: Dict[str, Optional[str]] = field(default_factory=dict) # item_id → location_id
    item_holders: Dict[str, Optional[str]] = field(default_factory=dict)   # item_id → npc_id or "player"

    # Revelation tracking — owned here, not on entities, so scenario data stays immutable
    revealed_facts: Set[str] = field(default_factory=set)       # KnowledgeItem fact_ids
    discovered_details: Set[str] = field(default_factory=set)   # SceneDetail detail_ids
    examined_items: Set[str] = field(default_factory=set)        # item_ids the player has examined

    # Conversation history per NPC (fed to LLM on each talk() call)
    conversation_history: Dict[str, List[ConversationTurn]] = field(default_factory=dict)

    # Player's evidence notebook — explicit additions, used to build accusation context
    notebook: List[str] = field(default_factory=list)           # fact_ids, detail_ids, item_ids

    # Locations the player has physically entered during this session
    visited_locations: Set[str] = field(default_factory=set)

    turn_count: int = 0
    session_id: str = field(default_factory=lambda: str(uuid.uuid4()))

    # ── Accessors ──────────────────────────────────────────────────────────────

    def get_npc_state(self, npc_id: str) -> CharacterState:
        return self.npc_states.get(npc_id, self.scenario.npcs[npc_id].state)

    def get_npc_disposition(self, npc_id: str) -> Disposition:
        return self.npc_dispositions.get(npc_id, self.scenario.npcs[npc_id].disposition)

    def get_npc_location(self, npc_id: str) -> Optional[str]:
        """Returns None if the NPC's whereabouts are currently unknown."""
        return self.npc_locations.get(npc_id)

    def get_item_holder(self, item_id: str) -> Optional[str]:
        return self.item_holders.get(item_id, self.scenario.items[item_id].holder_id)

    def get_item_location(self, item_id: str) -> Optional[str]:
        """Returns None if the item is currently held by someone."""
        if self.get_item_holder(item_id) is not None:
            return None
        return self.item_locations.get(item_id, self.scenario.items[item_id].location_id)

    def npcs_at(self, location_id: str) -> List[str]:
        """npc_ids whose current location matches location_id."""
        return [
            nid for nid in self.scenario.npcs
            if self.get_npc_location(nid) == location_id
        ]

    def items_at(self, location_id: str) -> List[str]:
        """item_ids currently resting at location_id (not held by anyone)."""
        return [
            iid for iid in self.scenario.items
            if self.get_item_location(iid) == location_id
        ]

    # ── Factory ────────────────────────────────────────────────────────────────

    @classmethod
    def start(cls, scenario: Scenario) -> "GameState":
        """Create a fresh GameState from a scenario."""
        return cls(
            scenario=scenario,
            clock=scenario.start_time,
            player_location_id=scenario.start_location_id,
            npc_locations=dict(scenario.npc_start_locations),
            visited_locations={scenario.start_location_id},
        )
