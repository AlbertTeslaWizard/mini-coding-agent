from rag.minimal_rag_v2 import split_markdown


def test_split_markdown_tracks_nested_section_paths():
    text = """# Title
intro

## Section A
alpha

### Sub A1
beta

## Section B
gamma
"""

    sections = dict(split_markdown(text))

    assert sections == {
        "Title": "intro",
        "Title > Section A": "alpha",
        "Title > Section A > Sub A1": "beta",
        "Title > Section B": "gamma",
    }
    assert "## Section B" not in sections["Title > Section A > Sub A1"]


def test_split_markdown_ignores_headings_inside_code_fences():
    text = """# Title
## Real
before

```python
# not a heading
## also not a heading
```

after
"""

    sections = dict(split_markdown(text))

    assert list(sections) == ["Title > Real"]
    assert "# not a heading" in sections["Title > Real"]
    assert "after" in sections["Title > Real"]
