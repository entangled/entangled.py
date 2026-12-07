from entangled.interface import Document
from entangled.config import ConfigUpdate, NamespaceDefault, AnnotationMethod
from entangled.model import ReferenceName
from entangled.io import VirtualFS, transaction

from pathlib import Path


fs = VirtualFS.from_dict({
    "a.md": """
First input:

``` {.python #a}
# part a
```

``` {.python file=a.py}
<<a>>
```
""".strip(),

    "b.md": """
Second input

``` {.python #a}
# part b
```

``` {.python file=b.py}
<<a>>
```
""".strip()})


def test_global_namespace():
    doc = Document()

    with transaction(fs=fs) as t:
        doc.config |= ConfigUpdate(
            version="2.4",
            namespace_default=NamespaceDefault.GLOBAL,
            annotation=AnnotationMethod.NAKED)

        doc.load_source(t, Path("a.md"))
        doc.load_source(t, Path("b.md"))

        refs = doc.reference_map
        cb = [refs[r] for r in refs.select_by_name(ReferenceName.from_str("a"))]
        assert len(cb) == 2
        assert cb[0].source.strip() == "# part a"
        assert cb[1].source.strip() == "# part b"

        source, _ = doc.target_text(Path("a.py"))
        assert source.splitlines() == ["# part a", "# part b"]


def test_private_namespace():
    doc = Document()

    with transaction(fs=fs) as t:
        doc.config |= ConfigUpdate(
            version="2.4",
            namespace_default=NamespaceDefault.PRIVATE,
            annotation=AnnotationMethod.NAKED)

        doc.load_source(t, Path("a.md"))
        doc.load_source(t, Path("b.md"))
        
        refs = doc.reference_map

        cb = [refs[r] for r in refs.select_by_name(ReferenceName.from_str("a.md::a"))]
        assert len(cb) == 1
        assert cb[0].source.strip() == "# part a"

        cb = [refs[r] for r in refs.select_by_name(ReferenceName.from_str("b.md::a"))]
        assert len(cb) == 1
        assert cb[0].source.strip() == "# part b"

        source, _ = doc.target_text(Path("a.py"))
        assert source.splitlines() == ["# part a"]

        source, _ = doc.target_text(Path("b.py"))
        assert source.splitlines() == ["# part b"]



fs_cross = VirtualFS.from_dict({
    "a.md": """
---
entangled:
    version: "2.4"
    namespace: a
---

``` {.python #test}
# part a
<<inner>>
```

``` {.python #inner}
# inner a
```

``` {.python file=a.py}
<<test>>
```
""".strip(),

    "b.md": """
---
entangled:
    version: "2.4"
    namespace: b
---

``` {.python #a::test}
# part b
<<inner>>
```

``` {.python #inner}
# inner b
```
""".strip()})


def test_add_to_other_namespace():
    doc = Document()

    with transaction(fs=fs_cross) as t:
        doc.config |= ConfigUpdate(version="2.4", annotation=AnnotationMethod.NAKED)
        doc.load_source(t, Path("a.md"))
        doc.load_source(t, Path("b.md"))

        refs = doc.reference_map
        cb = [refs[r] for r in refs.select_by_name(ReferenceName.from_str("a::test"))]
        assert [c.source.splitlines()[0] for c in cb] == ["# part a", "# part b"]
        assert not refs.has_name(ReferenceName.from_str("b::a::test"))

        # references inside `#a::test` resolve in namespace `a`
        source, _ = doc.target_text(Path("a.py"))
        assert source.splitlines() == ["# part a", "# inner a", "# part b", "# inner a"]

        # stitching needs annotated output
        doc.tangle(t, AnnotationMethod.STANDARD)

    # stitching back round-trips the cross-namespace block unchanged
    b_before = fs_cross[Path("b.md")].content
    with transaction(fs=fs_cross) as t:
        doc.stitch(t)
    assert fs_cross[Path("b.md")].content == b_before


fs_cross_quarto = VirtualFS.from_dict({
    "a.md": """
---
entangled:
    version: "2.4"
    style: basic
    namespace: a
---

```python
#| id: test
# part a
<<inner>>
```

```python
#| id: inner
# inner a
```

```python
#| file: a.py
<<test>>
```
""".strip(),

    "b.md": """
---
entangled:
    version: "2.4"
    style: basic
    namespace: b
---

```python
#| id: a::test
# part b
<<inner>>
```

```python
#| id: inner
# inner b
```
""".strip()})


def test_add_to_other_namespace_quarto():
    doc = Document()

    with transaction(fs=fs_cross_quarto) as t:
        doc.config |= ConfigUpdate(version="2.4", annotation=AnnotationMethod.NAKED)
        doc.load_source(t, Path("a.md"))
        doc.load_source(t, Path("b.md"))

        refs = doc.reference_map
        cb = [refs[r] for r in refs.select_by_name(ReferenceName.from_str("a::test"))]
        assert [c.source.splitlines()[0] for c in cb] == ["# part a", "# part b"]
        assert not refs.has_name(ReferenceName.from_str("b::a::test"))

        source, _ = doc.target_text(Path("a.py"))
        assert source.splitlines() == ["# part a", "# inner a", "# part b", "# inner a"]

        # stitching needs annotated output
        doc.tangle(t, AnnotationMethod.STANDARD)

    b_before = fs_cross_quarto[Path("b.md")].content
    with transaction(fs=fs_cross_quarto) as t:
        doc.stitch(t)
    assert fs_cross_quarto[Path("b.md")].content == b_before
