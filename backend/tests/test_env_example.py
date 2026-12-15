"""Guard: .env.example is committed, so it must never contain a real secret."""

from pathlib import Path

ENV_EXAMPLE = Path(__file__).resolve().parents[2] / ".env.example"


def test_env_example_has_no_secret_values():
    for line in ENV_EXAMPLE.read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            if "KEY" in key or "SECRET" in key or "TOKEN" in key:
                assert value.strip() == "", f"{key} must be empty in .env.example"
