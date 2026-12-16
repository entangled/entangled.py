import rich_click as click

from .main import main

from ..interface import Document
from ..io import transaction, TransactionMode
from ..errors.user import UserError


@main.command()
@click.option("-f", "--force", is_flag=True, help="force overwrite on conflict")
@click.option("-s", "--show", is_flag=True, help="only show, don't act")
@click.option("--unsafe", is_flag=True,
              help="allow writing outside the project directory for this run")
def stitch(*, force: bool = False, show: bool = False, unsafe: bool = False):
    """Stitch code changes back into the documentation."""
    if show:
        mode = TransactionMode.SHOW
    elif force:
        mode = TransactionMode.FORCE
    else:
        mode = TransactionMode.FAIL

    doc = Document()

    with transaction(mode, guard=doc.guard(unsafe)) as t:
        doc.load(t)
        doc.load_all_code(t)
        doc.stitch(t)
