from enum import Enum

from ..io import filedb, FileCache, transaction
from ..interface import Document
from ..errors.user import UserError

from .main import main

import logging

import rich_click as click


class Action(Enum):
    NOTHING = 0
    TANGLE = 1
    STITCH = 2


def sync_action(doc: Document) -> Action:
    input_file_list = doc.input_files()

    with filedb(readonly=True, fs=doc.context.fs) as db:
        changed = set(db.changed_files(doc.context.fs))

        if not all(f in db for f in input_file_list):
            return Action.TANGLE

        if not changed:
            return Action.NOTHING

        if changed.isdisjoint(db.managed_files):
            return Action.TANGLE

        if changed.issubset(db.managed_files):
            return Action.STITCH

        logging.error("changed: %s", [str(p) for p in changed])
        logging.error(
            "Both markdown and code seem to have changed, don't know what to do now."
        )
        return Action.NOTHING


def tangle(doc: Document, unsafe: bool = False):
    with transaction(guard=doc.guard(unsafe)) as t:
        doc.load(t)
        doc.tangle(t)
        t.clear_orphans()
        for h in doc.context.all_hooks:
            h.post_tangle(doc.reference_map)


def stitch(doc: Document, unsafe: bool = False):
    with transaction(guard=doc.guard(unsafe)) as t:
        doc.load(t)
        doc.load_all_code(t)
        doc.stitch(t)
    with transaction(guard=doc.guard(unsafe)) as t:
        doc.tangle(t)
        for h in doc.context.all_hooks:
            h.post_tangle(doc.reference_map)


def run_sync(unsafe: bool = False):
    doc = Document()
    match sync_action(doc):
        case Action.TANGLE:
            logging.info("Tangling.")
            tangle(doc, unsafe)

        case Action.STITCH:
            logging.info("Stitching.")
            stitch(doc, unsafe)

        case Action.NOTHING:
            pass


@main.command()
@click.option("--unsafe", is_flag=True,
              help="allow writing outside the project directory for this run")
def sync(*, unsafe: bool = False):
    """Be smart wether to tangle or stich"""
    run_sync(unsafe)
