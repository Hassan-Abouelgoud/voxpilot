import yaml

from voxpilot.config import DEFAULTS, TEMPLATE, Config, update_yaml_text


def test_template_is_valid_yaml_and_has_defaults():
    data = yaml.safe_load(TEMPLATE)
    assert data["assistant"]["name"] == "Hassan"
    assert data["stt"]["device"] is None
    assert data["custom_commands"] == []
    assert DEFAULTS == data


def test_load_creates_default_file(tmp_path):
    path = tmp_path / "sub" / "config.yaml"
    cfg = Config.load(path)
    assert path.exists()
    assert cfg.name == "Hassan"
    assert cfg.warnings == []


def test_user_values_override_defaults(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("assistant:\n  name: Jarvis\n  listen_timeout: 5\n", encoding="utf-8")
    cfg = Config.load(path)
    assert cfg.name == "Jarvis"
    assert cfg.get("assistant.listen_timeout") == 5
    assert cfg.get("assistant.chime") is True  # untouched default
    assert cfg.get("tts.engine") == "auto"


def test_invalid_values_fall_back_with_warning():
    cfg = Config({"assistant": {"chime": "loud", "wake_sensitivity": 7, "listen_timeout": True},
                  "tts": "nope"})
    assert cfg.get("assistant.chime") is True
    assert cfg.get("assistant.wake_sensitivity") == 1.0
    assert cfg.get("assistant.listen_timeout") == 8
    assert cfg.get("tts.engine") == "auto"
    assert len(cfg.warnings) == 4


def test_int_accepted_for_float_and_none_for_list():
    cfg = Config({"tts": {"volume": 1}, "assistant": {"wake_aliases": None}})
    assert cfg.get("tts.volume") == 1.0
    assert cfg.get("assistant.wake_aliases") == []
    assert cfg.warnings == []


def test_broken_file_uses_defaults(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("assistant: [unclosed", encoding="utf-8")
    cfg = Config.load(path)
    assert cfg.name == "Hassan"
    assert cfg.warnings and "Could not read" in cfg.warnings[0]


def test_non_mapping_file_uses_defaults(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("- just\n- a list\n", encoding="utf-8")
    assert Config.load(path).name == "Hassan"


def test_get_missing_returns_default():
    cfg = Config({})
    assert cfg.get("nope.nothing", 42) == 42
    assert cfg.get("assistant.name.deeper", "x") == "x"


def test_persist_keeps_comments(tmp_path):
    path = tmp_path / "config.yaml"
    cfg = Config.load(path)
    cfg.persist("assistant", "name", "Jarvis")
    cfg.persist("assistant", "wake_aliases", ["java is", "jarvis"])
    text = path.read_text(encoding="utf-8")
    assert "# The name your assistant answers to" in text
    reloaded = Config.load(path)
    assert reloaded.name == "Jarvis"
    assert reloaded.get("assistant.wake_aliases") == ["java is", "jarvis"]
    assert reloaded.get("tts.rate") == 170


def test_update_yaml_text_adds_missing_section_and_key():
    text = "assistant:\n  name: Bob\n"
    out = update_yaml_text(text, "ai", "enabled", True)
    assert yaml.safe_load(out) == {"assistant": {"name": "Bob"}, "ai": {"enabled": True}}
    out = update_yaml_text(out, "assistant", "chime", False)
    assert yaml.safe_load(out)["assistant"] == {"name": "Bob", "chime": False}


def test_update_yaml_text_quotes_strings_safely():
    out = update_yaml_text("assistant:\n  name: Bob\n", "assistant", "name", "yes: no # x")
    assert yaml.safe_load(out)["assistant"]["name"] == "yes: no # x"
    out = update_yaml_text(out, "stt", "device", None)
    assert yaml.safe_load(out)["stt"]["device"] is None
