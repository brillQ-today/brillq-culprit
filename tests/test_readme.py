"""The Python examples of the README run as they are printed."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def blocks(name):
    """The Python code of a document, without the indentation of a list."""
    found = re.findall(r"(?ms)^( *)```python\n(.*?)^ *```", (ROOT / name).read_text(encoding="utf-8"))
    return [re.sub(rf"(?m)^{indent}", "", code) for indent, code in found]


def test_the_example_of_the_readme(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "run.json").write_bytes((ROOT / "examples" / "rainfall-run.json").read_bytes())
    asked = []
    code, = blocks("README.md")
    exec(code, names := {"my_model": lambda prompt: asked.append(prompt) or '{"agent": "DataResearcher", "step": 3, "reason": "a guess"}'})
    first, *causes = capsys.readouterr().out.splitlines()
    assert first.startswith("Decisive step 3 DataResearcher 0.53") and [cause.split()[0] for cause in causes] == ["3", "1", "4"]
    assert len(asked) == 1 and names["result"].step == 3
