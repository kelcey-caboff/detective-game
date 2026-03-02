# Detective Game — MCP Text Adventure (PoC)

A proof-of-concept murder mystery text adventure that runs entirely through
[Claude Desktop](https://claude.ai/download) via the
[Model Context Protocol (MCP)](https://modelcontextprotocol.io). The LLM acts
as both Game Master and NPC voice; the server handles world state and game
logic.

The included scenario is *Death at Wetherby Hall*, a Victorian murder mystery
set in an English country house, October 1894.

---

## How it works

```
Claude Desktop - MCP server (mcp_server.py) - game logic - scenario YAML
```

Claude calls structured tools (`look_around`, `talk_to`, `examine`, `accuse`,
…) to interact with the world. The server maintains game state (room
contents, NPC knowledge, discovered evidence, visited locations) and returns
data packets that Claude narrates atmospherically in character.

NPCs have dialogue policies, secrets, and knowledge gated behind trigger
conditions. They will not volunteer incriminating information; the player must
earn it through investigation.

---

## Requirements

- Python 3.12+
- [Claude Desktop](https://claude.ai/download) with MCP support

---

## Setup

```bash
# Clone the repo
git clone <repo-url>
cd detective-game-2

# Create and activate a virtual environment
python3 -m venv .venv
source .venv/bin/activate        # macOS / Linux
# .venv\Scripts\activate         # Windows

# Install dependencies
pip install -r requirements.txt
```

---

## Configure Claude Desktop

Add the server to Claude Desktop's MCP configuration. The config file lives at:

- **macOS**: `~/Library/Application Support/Claude/claude_desktop_config.json`
- **Windows**: `%APPDATA%\Claude\claude_desktop_config.json`

```json
{
  "mcpServers": {
    "detective-game": {
      "command": "/absolute/path/to/detective-game-2/.venv/bin/python",
      "args": ["/absolute/path/to/detective-game-2/mcp_server.py"]
    }
  }
}
```

Restart Claude Desktop after saving. The `detective-game` server should appear
in the tools panel.

To load a different scenario, pass its path as a second argument:

```json
"args": ["/path/to/mcp_server.py", "/path/to/your_scenario.yaml"]
```

---

## Playing

Start a new Claude Desktop conversation and say something like:

> *"Let's go to Wetherby Hall. My name is [choose a name]."*

Claude will narrate the opening. From there you direct the investigation in natural language:
move between rooms, examine objects, interview NPCs, and eventually make an accusation.

### Available actions (called by Claude, not typed directly)

| Tool | What it does |
|------|-------------|
| `look_around` | Describe the current room, NPCs, and visible items |
| `move(direction)` | Move through an exit (e.g. "north", "east") |
| `examine(id)` | Examine an item, scene detail, or NPC (including bodies) |
| `pick_up(item_id)` | Take a portable item into inventory |
| `put_down(item_id)` | Leave a carried item in the current room |
| `talk_to(npc_id, utterance)` | Get NPC context for Claude to voice them |
| `commit_exchange(...)` | Persist a completed conversation and fire triggers |
| `show_item(npc_id, item_id)` | Show a carried item to an NPC |
| `add_to_notebook(id)` | Record a piece of evidence in the player's notebook |
| `accuse(suspect, method, location)` | Make a formal accusation |
| `game_status` | Current location, inventory, notebook, and clock |

---

## Project structure

```
mcp_server.py          # MCP server, tool definitions and session state
requirements.txt

game/
  state.py             # GameState, Scenario, MysteryRecord, format_clock
  actions.py           # Pure action functions (GameState × args → ActionResult)
  loader.py            # YAML/JSON → typed Scenario objects

npc/
  core.py              # NPC, CharacterState, KnowledgeItem, DialoguePolicy, ...

world/
  core.py              # Location, Item, SceneDetail, Exit, ...

scenarios/
  wetherby.yaml        # "Death at Wetherby Hall" scenario
```

---

## Writing a new scenario

Copy `scenarios/wetherby.yaml` and edit it. The server picks up the file path
from the second command-line argument, so no code changes are needed.

Key top-level fields:

```yaml
scenario_id: scenario_my_mystery
title: My Mystery
setting: Description shown to the LLM for atmosphere
clock_style: "12h"   # "12h" (e.g. "10:35 PM") or "24h" (e.g. "22:35")
start_location_id: location_entrance
start_time: "1943-11-04T20:00:00"

mystery:
  killer_id: npc_suspect
  method: "exact method string the player must match to win"
  location_id: location_crime_scene
```

NPCs support `state: dead` for bodies that can be examined but not spoken to.
Trigger conditions (`player_examines:item_id`, `player_mentions:keyword`, etc.)
gate when NPC knowledge or scene details become available.

---

## Limitations (PoC scope)

- **Single session**: game state is held in memory; restarting the server
  resets it. Save/load is not implemented.
- **stdio transport only**: the server runs as a local subprocess. Networked
  (SSE) transport is straightforward to add but not included.
- **No persistence**: conversation history and evidence are lost on restart.
