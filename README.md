# Catalyst

__\[work in progress\]__
__\[\#\-\-\-\-\-\-\-\-\-\-\-\-\-\-\-\]__

Converts NeoForge workspaces into Minecraft Bedrock add-ons (`.mcaddon`).

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Usage

```bash
mc2br path/to/workspace -o out
```

Output in `out/`:

- `<modid>_BP/`, `<modid>_RP/`: the behavior and resource packs
- `<modid>.mcaddon`: both packs zipped; double-click to import into Minecraft
- `report.md`: what was converted, what was skipped, and why

### Supported so far

- Catalyst interface
- Terminal
- Converting blockstates, blockmodels to storable data
- Automatically converting discovered `Block` subclasses and printing their blockstate data in the terminal

## Project layout

```
src/
  catalyst.py    what you actually run in the terminal
  constructors/
    block.py contains Block and BlockState classes
  catalyst-base/   contains recodings for elements for java parity and customizability
    behavior-pack/...
    resource-pack/...
  identify.py    simplifies workspace into JSON and identifies mod element types
  ollama/
    ollama.py      AI fallback for unknown mod elements, requires a beefy computer and --use-ollama in catalyst.py
    training-data/...
```
