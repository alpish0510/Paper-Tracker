from src.env import load_env


def test_load_env(tmp_path, monkeypatch):
    monkeypatch.delenv("PT_A", raising=False)
    monkeypatch.delenv("PT_B", raising=False)
    monkeypatch.delenv("PT_EMPTY", raising=False)
    monkeypatch.setenv("PT_SET", "from-env")
    f = tmp_path / ".env"
    f.write_text("# comment\n\nPT_A=abc=def\nPT_B = \"quoted\"\nPT_EMPTY=\nPT_SET=from-file\njunk\n")
    load_env(str(f))
    import os
    assert os.environ["PT_A"] == "abc=def"
    assert os.environ["PT_B"] == "quoted"
    assert "PT_EMPTY" not in os.environ
    assert os.environ["PT_SET"] == "from-env"
    load_env(str(tmp_path / "missing"))  # no file: nothing happens
