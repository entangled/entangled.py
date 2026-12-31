from entangled.config import ConfigUpdate
from entangled.hooks import header, quarto_attributes, shebang, spdx_license
from entangled.interface import Document
from entangled.model import ReferenceName, ReferenceId
from entangled.io import VirtualFS, transaction
from pathlib import PurePath, Path


eol = "\n"

XML_DECLARATION = '<?xml version="1.0" encoding="UTF-8"?>'

INPUT_MD = f"""
An XML file with a header!

``` {{.xml file=test.xml header=1}}
{XML_DECLARATION}
<<body>>
```

``` {{.xml #body}}
<hello/>
```
"""

fs = VirtualFS.from_dict({"input.md": INPUT_MD})


def test_header():
    doc = Document()
    doc.config |= ConfigUpdate(version="2.4", hooks=["header"])

    with transaction(fs=fs) as t:
        doc.load_source(t, Path("input.md"))
        doc.tangle(t)

    assert fs[Path("test.xml")].content.split(eol)[0] == "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"


def test_header_round_trip():
    doc = Document()
    doc.config |= ConfigUpdate(version="2.4", hooks=["header"])
    fs = VirtualFS.from_dict({"input.md": INPUT_MD})

    with transaction(fs=fs) as t:
        doc.load_source(t, Path("input.md"))
        doc.tangle(t)

    ref = ReferenceId(ReferenceName((), "test.xml"), PurePath("input.md"), 0)
    assert doc.reference_map[ref].header == XML_DECLARATION + eol

    tangled = fs[Path("test.xml")].content
    modified = VirtualFS.from_dict({
        "test.xml": tangled.replace("<hello/>", "<goodbye/>")
    })
    with transaction(fs=modified) as t:
        doc.load_code(t, Path("test.xml"))

    md_content, _ = doc.source_text(Path("input.md"))
    assert md_content == INPUT_MD.replace("<hello/>", "<goodbye/>")


def tangle_script(header: int) -> list[str]:
    doc = Document()
    doc.config |= ConfigUpdate(version="2.4", hooks=["shebang", "spdx_license", "header"])
    fs = VirtualFS.from_dict({
        "input.md": f"""
``` {{.python file=test.py header={header}}}
#!/usr/bin/env python
# coding: utf-8
print("hello")
```
"""
    })
    with transaction(fs=fs) as t:
        doc.load_source(t, Path("input.md"))
        doc.tangle(t)
    return fs[Path("test.py")].content.splitlines()


def test_header_runs_before_shebang():
    # Hooks are stored in a set, so check the priorities as well as the result.
    assert quarto_attributes.Hook.priority() < header.Hook.priority()
    assert header.Hook.priority() < shebang.Hook.priority()
    assert header.Hook.priority() < spdx_license.Hook.priority()

    lines = tangle_script(1)
    assert lines[0] == "#!/usr/bin/env python"
    assert "~/~ begin" in lines[1]
    assert lines[2] == "# coding: utf-8"


def test_negative_header_is_ignored():
    # The shebang hook still takes the first line.
    assert tangle_script(-1) == tangle_script(0)
