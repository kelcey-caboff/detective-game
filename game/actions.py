from dataclasses import dataclass
from typing import Dict, List, Optional, Any

from npc.core import CharacterState
from game.state import GameState, ConversationTurn, format_clock


# ── Result ─────────────────────────────────────────────────────────────────────

@dataclass
class ActionResult:
    success: bool
    data: Dict[str, Any]
    message: str = ""    # short summary for logging / debug; not player-facing prose


# ── Internal helpers ───────────────────────────────────────────────────────────

_TALKABLE = {CharacterState.ALIVE}


def _npc_live_packet(state: GameState, npc_id: str) -> Dict[str, Any]:
    """NPC prompt packet with current GameState overrides applied."""
    npc = state.scenario.npcs[npc_id]
    packet = npc.to_prompt_packet()
    packet["state"] = state.get_npc_state(npc_id).value
    packet["disposition"] = state.get_npc_disposition(npc_id).value
    packet["age"] = npc.age(state.clock)
    return packet


def _evaluate_triggers(
    state: GameState,
    event: str,
    npc_scope: Optional[str] = None,
) -> List[str]:
    """
    Fire an event string against trigger_conditions in the current scene.

    Marks newly revealed/discovered entities in GameState and returns their IDs.
    Checks:
      - SceneDetails in the current location (always)
      - KnowledgeItems on NPCs: if npc_scope is given, only that NPC is checked;
        otherwise all present talkable NPCs are checked.

    npc_scope should be set whenever the event arose from a directed interaction
    (e.g. talking to or showing an item to a specific NPC) so that a bystander's
    knowledge isn't inadvertently revealed.
    """
    newly: List[str] = []
    location = state.scenario.locations[state.player_location_id]

    for detail in location.scene_details.values():
        if event in detail.trigger_conditions:
            if detail.detail_id not in state.discovered_details:
                state.discovered_details.add(detail.detail_id)
                newly.append(detail.detail_id)

    npc_ids = (
        [npc_scope]
        if npc_scope
        else state.npcs_at(state.player_location_id)
    )
    for npc_id in npc_ids:
        # When scanning bystanders, skip non-talkable NPCs so their
        # knowledge isn't inadvertently revealed. When a specific NPC
        # is targeted (e.g. examining a body), always check.
        if npc_scope is None and state.get_npc_state(npc_id) not in _TALKABLE:
            continue
        for ki in state.scenario.npcs[npc_id].knowledge.values():
            if event in ki.trigger_conditions:
                if ki.fact_id not in state.revealed_facts:
                    state.revealed_facts.add(ki.fact_id)
                    newly.append(ki.fact_id)

    return newly


# ── Actions ────────────────────────────────────────────────────────────────────

def look_around(state: GameState) -> ActionResult:
    """
    Return a view of the current location suitable for building an LLM prompt.

    Only scene details already discovered by the player are included.
    Concealed items are omitted.
    """
    location = state.scenario.locations[state.player_location_id]
    loc_packet = location.to_prompt_packet()

    loc_packet["scene_details"] = {
        did: d for did, d in loc_packet["scene_details"].items()
        if did in state.discovered_details
    }

    return ActionResult(
        success=True,
        data={
            "location": loc_packet,
            "npcs_present": [
                _npc_live_packet(state, nid)
                for nid in state.npcs_at(state.player_location_id)
            ],
            "items_visible": [
                state.scenario.items[iid].to_prompt_packet()
                for iid in state.items_at(state.player_location_id)
                if not state.scenario.items[iid].concealed
            ],
            "inventory": list(state.player_inventory),
            "clock": state.clock.isoformat(),
            "clock_display": format_clock(
                state.clock, state.scenario.clock_style
            ),
        },
    )


def move(state: GameState, direction: str) -> ActionResult:
    """Move the player through the named exit, returning the new scene view."""
    location = state.scenario.locations[state.player_location_id]
    exit_ = next(
        (e for e in location.exits if e.direction.lower() == direction.lower()),
        None,
    )

    if exit_ is None:
        return ActionResult(success=False, data={}, message=f"No exit '{direction}' from here.")

    if exit_.locked:
        has_key = exit_.key_id and exit_.key_id in state.player_inventory
        if not has_key:
            msg = "The way is locked."
            if exit_.key_id:
                msg += f" You need {exit_.key_id}."
            return ActionResult(success=False, data={"direction": direction}, message=msg)

    if exit_.destination_id not in state.scenario.locations:
        return ActionResult(success=False, data={}, message="That destination does not exist in this scenario.")

    state.player_location_id = exit_.destination_id
    state.visited_locations.add(exit_.destination_id)
    state.turn_count += 1
    return look_around(state)


def examine(state: GameState, entity_id: str) -> ActionResult:
    """
    Examine an item or scene detail.

    Fires player_examines:<entity_id> through the trigger evaluator,
    potentially unlocking scene details or NPC knowledge.
    """
    event = f"player_examines:{entity_id}"

    # Item in reach (carried or in current room)
    if entity_id in state.scenario.items:
        in_reach = (
            entity_id in state.player_inventory
            or state.get_item_location(entity_id) == state.player_location_id
        )
        if not in_reach:
            return ActionResult(success=False, data={}, message=f"{entity_id} is not accessible here.")

        state.examined_items.add(entity_id)
        newly = _evaluate_triggers(state, event)
        state.turn_count += 1
        return ActionResult(
            success=True,
            data={
                "item": state.scenario.items[entity_id].to_prompt_packet(),
                "newly_triggered": newly,
            },
        )

    # SceneDetail in current location
    location = state.scenario.locations[state.player_location_id]
    if entity_id in location.scene_details:
        detail = location.scene_details[entity_id]
        state.discovered_details.add(entity_id)
        newly = _evaluate_triggers(state, event)
        state.turn_count += 1
        return ActionResult(
            success=True,
            data={
                "scene_detail": {
                    "detail_id": detail.detail_id,
                    "description": detail.description,
                    "tags": list(detail.tags),
                    "entity_refs": list(detail.entity_refs),
                },
                "newly_triggered": newly,
            },
        )

    # NPC in current location — handles bodies, incapacitated persons, etc.
    if entity_id in state.scenario.npcs:
        if state.get_npc_location(entity_id) != state.player_location_id:
            return ActionResult(
                success=False, data={},
                message=f"{entity_id} is not here.",
            )
        newly = _evaluate_triggers(
            state, f"player_examines:{entity_id}", npc_scope=entity_id
        )
        state.turn_count += 1
        return ActionResult(
            success=True,
            data={
                "npc": _npc_live_packet(state, entity_id),
                "newly_triggered": newly,
            },
        )

    return ActionResult(success=False, data={}, message=f"Nothing called '{entity_id}' here.")


def pick_up(state: GameState, item_id: str) -> ActionResult:
    """Pick up an item from the current location into the player's inventory."""
    if item_id not in state.scenario.items:
        return ActionResult(success=False, data={}, message=f"No such item: {item_id}.")

    item = state.scenario.items[item_id]

    if state.get_item_location(item_id) != state.player_location_id:
        return ActionResult(success=False, data={}, message=f"{item.name} is not here.")

    if not item.portable:
        return ActionResult(success=False, data={}, message=f"{item.name} cannot be taken.")

    state.item_holders[item_id] = "player"
    state.item_locations[item_id] = None
    state.player_inventory.append(item_id)
    state.turn_count += 1

    return ActionResult(
        success=True,
        data={"item_id": item_id, "inventory": list(state.player_inventory)},
        message=f"Picked up {item.name}.",
    )


def put_down(state: GameState, item_id: str) -> ActionResult:
    """Place a carried item into the current location."""
    if item_id not in state.player_inventory:
        return ActionResult(success=False, data={}, message=f"You are not carrying {item_id}.")

    item = state.scenario.items[item_id]
    state.player_inventory.remove(item_id)
    state.item_holders[item_id] = None
    state.item_locations[item_id] = state.player_location_id
    state.turn_count += 1

    return ActionResult(
        success=True,
        data={"item_id": item_id, "location_id": state.player_location_id},
        message=f"Put down {item.name}.",
    )


def talk_context(state: GameState, npc_id: str) -> ActionResult:
    """
    Build the context packet the MCP layer needs to make an LLM call for this NPC.

    This does not make the LLM call itself. The caller should:
      1. Use the returned data to call the LLM.
      2. Call record_turn() with both sides of the exchange.
    """
    if npc_id not in state.scenario.npcs:
        return ActionResult(success=False, data={}, message=f"No such character: {npc_id}.")

    if state.get_npc_location(npc_id) != state.player_location_id:
        return ActionResult(success=False, data={}, message=f"{npc_id} is not here.")

    if state.get_npc_state(npc_id) not in _TALKABLE:
        label = state.get_npc_state(npc_id).value
        return ActionResult(success=False, data={}, message=f"{npc_id} cannot converse ({label}).")

    history = state.conversation_history.get(npc_id, [])

    return ActionResult(
        success=True,
        data={
            "npc": _npc_live_packet(state, npc_id),
            "conversation_history": [
                {"role": t.role, "content": t.content, "timestamp": t.timestamp.isoformat()}
                for t in history
            ],
            "clock": state.clock.isoformat(),
            "clock_display": format_clock(
                state.clock, state.scenario.clock_style
            ),
            "player_location_id": state.player_location_id,
        },
    )


def record_turn(
    state: GameState,
    npc_id: str,
    player_utterance: str,
    npc_reply: str,
    mentions: Optional[List[str]] = None,
) -> ActionResult:
    """
    Persist a completed conversation exchange and fire mention-based triggers.

    'mentions' is a list of keywords extracted by the LLM from the exchange
    (e.g. ["orchids", "smell"]) that map to player_mentions:<keyword> events.
    """
    history = state.conversation_history.setdefault(npc_id, [])
    now = state.clock
    history.append(ConversationTurn(role="player", content=player_utterance, timestamp=now))
    history.append(ConversationTurn(role="npc",    content=npc_reply,        timestamp=now))

    newly: List[str] = []
    for keyword in (mentions or []):
        newly += _evaluate_triggers(state, f"player_mentions:{keyword}", npc_scope=npc_id)

    state.turn_count += 1
    return ActionResult(success=True, data={"newly_triggered": newly})


def show_item(state: GameState, npc_id: str, item_id: str) -> ActionResult:
    """
    Show a carried item to an NPC.

    Fires player_shows:<item_id> through the trigger evaluator, potentially
    revealing NPC knowledge. The returned context packet can be fed back into
    the LLM to generate the NPC's reaction; call record_turn() afterwards.
    """
    if npc_id not in state.scenario.npcs:
        return ActionResult(success=False, data={}, message=f"No such character: {npc_id}.")

    if state.get_npc_location(npc_id) != state.player_location_id:
        return ActionResult(success=False, data={}, message=f"{npc_id} is not here.")

    if item_id not in state.player_inventory:
        return ActionResult(success=False, data={}, message=f"You are not carrying {item_id}.")

    if state.get_npc_state(npc_id) not in _TALKABLE:
        return ActionResult(success=False, data={}, message=f"{npc_id} cannot respond.")

    newly = _evaluate_triggers(state, f"player_shows:{item_id}", npc_scope=npc_id)
    state.turn_count += 1

    return ActionResult(
        success=True,
        data={
            "npc": _npc_live_packet(state, npc_id),
            "item": state.scenario.items[item_id].to_prompt_packet(),
            "newly_triggered": newly,
        },
    )


def add_to_notebook(state: GameState, entity_id: str) -> ActionResult:
    """Add a fact_id, detail_id, or item_id to the player's evidence notebook."""
    if entity_id in state.notebook:
        return ActionResult(
            success=True,
            data={"notebook": list(state.notebook)},
            message="Already in notebook.",
        )

    state.notebook.append(entity_id)
    return ActionResult(
        success=True,
        data={"notebook": list(state.notebook)},
        message=f"Added {entity_id} to notebook.",
    )


def accuse(
    state: GameState,
    suspect_id: str,
    method: str,
    location_id: str,
) -> ActionResult:
    """
    Make a formal accusation. Checked against the sealed MysteryRecord.

    'method' should be normalised by the MCP layer before calling here
    (e.g. via a brief LLM classification step) so that string comparison is fair.
    """
    mystery = state.scenario.mystery

    if location_id not in state.scenario.locations:
        return ActionResult(
            success=False, data={},
            message=f"Unknown location_id: {location_id}.",
        )

    if location_id not in state.visited_locations:
        return ActionResult(
            success=True,
            data={
                "correct": False,
                "wrong": ["location_not_visited"],
                "suspect_id": suspect_id,
                "method": method,
                "location_id": location_id,
            },
        )

    wrong = []
    if suspect_id != mystery.killer_id:
        wrong.append("suspect")
    if method.strip().lower() != mystery.method.strip().lower():
        wrong.append("method")
    if location_id != mystery.location_id:
        wrong.append("location")

    correct = len(wrong) == 0
    return ActionResult(
        success=True,
        data={
            "correct": correct,
            "wrong": wrong,
            "suspect_id": suspect_id,
            "method": method,
            "location_id": location_id,
        },
        message="Correct." if correct else f"Wrong: {', '.join(wrong)}.",
    )
