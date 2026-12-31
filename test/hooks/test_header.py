from entangled.config import ConfigUpdate
from entangled.interface import Document
from entangled.model import ReferenceName, ReferenceId
from entangled.io import VirtualFS, transaction
from pathlib import PurePath, Path


eol = "\n"

fs = VirtualFS.from_dict({
    "input.md": f"""
An XML file with a header!

``` {{.xml file=test.xml header=1}}
<?xml version="1.0" encoding="UTF-8"?>
<<body>>
```

``` {{.xml #body}}
<hello/>
```
"""
})


def test_header():
    doc = Document()
    doc.config |= ConfigUpdate(version="2.4", hooks=["header"])

    with transaction(fs=fs) as t:
        doc.load_source(t, Path("input.md"))
        doc.tangle(t)

    assert fs[Path("test.xml")].content.split(eol)[0] == "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
