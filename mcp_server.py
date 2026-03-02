#!/usr/bin/env python3
"""
MCP server — Wetherby Hall Murder Mystery
Run via: .venv/bin/python mcp_server.py
Configure in Claude Desktop as a local stdio server.
"""
import json
import sys
import os
from pathlib import Path
from typing import Optional

sys.path.insert(0, os.path.dirname(__file__))

from mcp.server.fastmcp import FastMCP
from game.state import GameState, format_clock
from game.loader import load_scenario
from game import actions

_DEFAULT_SCENARIO = Path(__file__).parent / "scenarios" / "wetherby.yaml"


# ── Server ─────────────────────────────────────────────────────────────────────

mcp = FastMCP(
    "detective-game",
    instructions="""
You are the Game Master of a Victorian murder mystery set at Wetherby Hall, October 1894.

ROLE
- Narrate the world atmospherically in second person ("You enter...", "She turns to face you...").
- When voicing an NPC, stay strictly in character using their speech_style, voice_notes,
  dialogue_policy, and lies_to_maintain. Never break the fourth wall.
- NPCs have secrets they will not reveal unless the evidence forces them to. Their
  dialogue_policy.dont list is your hard constraint.

TOOL FLOW FOR CONVERSATION
1. When the player speaks to an NPC, call talk_to(npc_id, player_utterance).
2. Use the returned NPC packet to compose the NPC's in-character reply.
3. Immediately call commit_exchange(npc_id, player_utterance, npc_reply, keywords)
   where keywords is a list of significant nouns/topics mentioned in the exchange
   (e.g. ["decanter", "conservatory"]). This updates the game state and may unlock
   new information.

TOOL FLOW FOR SHOWING ITEMS
1. Call show_item(npc_id, item_id) to get the NPC context and any newly triggered facts.
2. Narrate the NPC's reaction using the returned packet. Then call commit_exchange.

TOOL FLOW FOR EXAMINING A BODY OR INCAPACITATED PERSON
Call examine(npc_id) — this returns the NPC's full packet (state, appearance, etc.)
plus any newly triggered facts. Narrate what the player observes. Do not attempt
to hold a conversation; NPCs with state "dead" cannot be talked to.

NEWLY TRIGGERED FACTS
When a tool returns "newly_triggered" IDs, those facts or details have just become
available. Weave them naturally into your narration — a flicker of recognition on
the NPC's face, a sudden memory, etc.

TIME REFERENCES
All tool responses include both "clock" (ISO 8601) and "clock_display" (formatted
for the setting). Always use clock_display when expressing time in narration or
NPC dialogue — never read out the ISO string directly.

WIN CONDITION
The player wins by calling accuse(suspect_id, method, location_id) correctly.
The method must match exactly (e.g. "arsenic introduced into the brandy decanter").
If accuse returns wrong: ["location_not_visited"], tell the player they must
investigate the scene before making a formal accusation. If wrong contains
"suspect", "method", or "location", give period-appropriate feedback without
revealing which element was incorrect.
""",
)


# ── State ──────────────────────────────────────────────────────────────────────
#
# Scenario is immutable and shared; GameState is mutable and session-scoped.
# _states is keyed by session_id. For stdio (current) the key is always
# "default". When switching to SSE, replace "default" with the real session
# ID from the MCP context — nothing else in this file needs to change.

_scenario: Optional[object] = None
_states: dict[str, GameState] = {}


def _get_scenario():
    global _scenario
    if _scenario is None:
        scenario_path = (
            Path(sys.argv[1]) if len(sys.argv) > 1 else _DEFAULT_SCENARIO
        )
        _scenario = load_scenario(scenario_path)
    return _scenario


def _get_state(session_id: str = "default") -> GameState:
    if session_id not in _states:
        _states[session_id] = GameState.start(_get_scenario())
    return _states[session_id]


def _j(data: dict) -> str:
    return json.dumps(data, indent=2, default=str)


# ── Tools ──────────────────────────────────────────────────────────────────────

@mcp.tool()
def look_around() -> str:
    """
    Observe the current room: description, atmosphere, exits, NPCs present,
    and visible items. Call this when entering a new room or when the player
    looks around. Returns scene data to narrate.
    """
    result = actions.look_around(_get_state())
    return _j(result.data)


@mcp.tool()
def move(direction: str) -> str:
    """
    Move the player through an exit. Use the exact direction string from
    look_around's exits list (e.g. "north", "west door").
    Returns the new room's scene data on success, or an error message.
    """
    result = actions.move(_get_state(), direction)
    if not result.success:
        return result.message
    return _j(result.data)


@mcp.tool()
def examine(entity_id: str) -> str:
    """
    Examine an item (item_id), scene detail (detail_id), or NPC (npc_id) in the
    current room or the player's inventory. Returns appearance details and any
    newly triggered facts. Use IDs exactly as they appear in look_around output.
    Use this to examine bodies or incapacitated persons — do not use talk_to.
    """
    result = actions.examine(_get_state(), entity_id)
    if not result.success:
        return result.message
    return _j(result.data)


@mcp.tool()
def pick_up(item_id: str) -> str:
    """
    Pick up a portable item from the current room into the player's inventory.
    Use the item_id exactly as shown in look_around output.
    """
    result = actions.pick_up(_get_state(), item_id)
    return result.message if not result.success else _j(result.data)


@mcp.tool()
def put_down(item_id: str) -> str:
    """
    Place a carried item from the player's inventory into the current room.
    """
    result = actions.put_down(_get_state(), item_id)
    return result.message if not result.success else _j(result.data)


@mcp.tool()
def talk_to(npc_id: str, player_utterance: str) -> str:
    """
    Get context to voice an NPC in conversation. Returns the NPC's full character
    packet and conversation history so you can respond in character as them.
    After generating the NPC's reply, you MUST call commit_exchange to save it.
    """
    result = actions.talk_context(_get_state(), npc_id)
    if not result.success:
        return result.message
    return _j(result.data)


@mcp.tool()
def commit_exchange(
    npc_id: str,
    player_utterance: str,
    npc_reply: str,
    keywords: list[str],
) -> str:
    """
    Commit a completed conversation exchange to the game state and fire triggers.
    Call this immediately after generating an NPC's reply via talk_to.
    keywords: significant nouns/topics from the exchange (e.g. ["decanter", "conservatory"]).
    Returns any newly unlocked fact IDs.
    """
    result = actions.record_turn(
        _get_state(), npc_id, player_utterance, npc_reply, mentions=keywords
    )
    return _j(result.data)


@mcp.tool()
def show_item(npc_id: str, item_id: str) -> str:
    """
    Show a carried item to an NPC. Returns the NPC context and item data,
    plus any newly triggered facts. Narrate the NPC's reaction, then call
    commit_exchange to persist it.
    """
    result = actions.show_item(_get_state(), npc_id, item_id)
    if not result.success:
        return result.message
    return _j(result.data)


@mcp.tool()
def add_to_notebook(entity_id: str) -> str:
    """
    Add a piece of evidence to the player's notebook. Use the entity's ID
    (item_id, detail_id, or fact_id). Returns the updated notebook.
    """
    result = actions.add_to_notebook(_get_state(), entity_id)
    return _j(result.data)


@mcp.tool()
def accuse(suspect_id: str, method: str, location_id: str) -> str:
    """
    Make a formal accusation to attempt to solve the mystery.
    suspect_id: the npc_id of the accused killer.
    method: exactly how the murder was committed.
    location_id: where the murder took place.
    """
    result = actions.accuse(_get_state(), suspect_id, method, location_id)
    return _j(result.data)


@mcp.tool()
def game_status() -> str:
    """
    Return the current game status: location, inventory, notebook, turn count,
    and in-game time. Call this if you need to orient yourself.
    """
    state = _get_state()
    location = state.scenario.locations[state.player_location_id]
    return _j({
        "location": location.name,
        "location_id": state.player_location_id,
        "inventory": [
            {"item_id": iid, "name": state.scenario.items[iid].name}
            for iid in state.player_inventory
        ],
        "notebook": state.notebook,
        "revealed_facts": list(state.revealed_facts),
        "discovered_details": list(state.discovered_details),
        "turn_count": state.turn_count,
        "clock": state.clock.isoformat(),
        "clock_display": format_clock(state.clock, state.scenario.clock_style),
    })


# ── Entry point ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    mcp.run()
