# Contributing to VoxPilot

Thanks for helping! Bug reports, new voice commands and translations are all welcome.

## Development setup

```bash
git clone https://github.com/Hassan-Abouelgoud/voxpilot
cd voxpilot
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest            # run the tests
ruff check .      # lint
voxpilot --text   # try commands by typing, no microphone needed
```

## Adding a voice command

1. Pick the module in `voxpilot/commands/` that fits (or create one and register it in
   `voxpilot/commands/__init__.py`).
2. Write a handler. It receives the context, plus any named groups from your pattern,
   and returns the sentence to speak (or `None` to stay silent):

   ```python
   def coffee(ctx, size: str = "medium") -> str:
       return f"One {size} coffee coming up... just kidding, I'm a computer."

   reg.add("coffee", r"make me an? (?P<size>small|medium|large)? ?coffee",
           "Make coffee", ["make me a coffee"], "Fun")(coffee)
   ```

3. Patterns are matched against **normalised** text: lower case, no punctuation,
   contractions expanded (`what's` becomes `what is`), and politeness words removed
   (*please*, *can you*, ...).
4. Add the phrase to `tests/test_commands.py`. The test suite also checks that every
   `examples` entry triggers its own command.
5. Keep it cross-platform. Use the helpers in `voxpilot/platform_utils.py` and handle
   Linux, Windows and macOS (or reply politely when something isn't supported).

## Guidelines

- No new heavy dependencies. VoxPilot is meant to stay small.
- Never run destructive actions without `ctx.confirm(...)`.
- Handlers must not raise for expected failures. Return a helpful sentence instead.
- Run `pytest` and `ruff check .` before opening a pull request.
