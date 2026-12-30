"""What every PDF tool shares: opening, page selection and saving, with the same refusals.

Runs in the sandbox process. A tool only has to say what happens between open_pdf and save_pdf.
"""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any

from pydantic import Field

from app.tools.base import ToolError, ToolLimits

if TYPE_CHECKING:
    # Slow to load, and the API imports this module too.
    import pikepdf

_RANGE = r"\s*[0-9]{1,6}(\s*-\s*[0-9]{1,6})?\s*"
# Same format as the website: "1-3, 5". Long enough for every second page of the longest document.
PageRanges = Annotated[str, Field(max_length=4000, pattern=rf"^{_RANGE}(,{_RANGE})*$")]


def select_pages(pages: str | None, page_count: int) -> list[int]:
    """Convert "1-3, 5" to sorted zero-based page indexes. None means every page."""
    if pages is None:
        return list(range(page_count))
    selected: set[int] = set()
    for part in pages.split(","):
        first, _, last = part.partition("-")
        start, end = int(first), int(last or first)
        if not 1 <= start <= end <= page_count:
            raise ToolError("invalid_pages")
        selected.update(range(start - 1, end))
    return sorted(selected)


def ran_out_of_memory(warnings: list) -> bool:
    """Whether the PDF library dropped content because of the memory limit.

    It treats a failed allocation as damage to work around: it logs a warning, leaves the object
    out and carries on, so the output would look fine but lack part of the document.
    """
    return any(
        re.search(r"bad.alloc|memory error|insufficient memory", str(warning))
        for warning in warnings
    )


@contextmanager
def open_pdf(source: Path, limits: ToolLimits) -> Iterator["pikepdf.Pdf"]:
    """Open an untrusted PDF. Damage found later, inside the block, is reported the same way."""
    import pikepdf

    try:
        # Recovery is off because a repaired file can silently lose pages.
        with pikepdf.open(source, attempt_recovery=False, suppress_warnings=True) as pdf:
            if pdf.is_encrypted:
                # Saving would silently remove the owner's restrictions.
                raise ToolError("password_protected")
            page_count = len(pdf.pages)
            if page_count == 0:
                raise ToolError("invalid_file")
            if page_count > limits.max_pdf_pages:
                raise ToolError("too_many_pages")
            yield pdf
            # Also what a tool copied from here into another document.
            _check_memory(pdf)
    except pikepdf.PasswordError:
        raise ToolError("password_protected") from None
    except pikepdf.PdfError:
        raise ToolError("invalid_file") from None


def save_pdf(pdf: "pikepdf.Pdf", target: Path, **options: Any) -> None:
    # Given a path, save() may want to create a temporary file, which the sandbox forbids.
    with target.open("wb") as output:
        pdf.save(output, **options)
    _check_memory(pdf)


def _check_memory(pdf: "pikepdf.Pdf") -> None:
    if ran_out_of_memory(pdf.get_warnings()):
        raise ToolError("processing_failed")


def is_signature(value: object) -> bool:
    import pikepdf

    return isinstance(value, pikepdf.Dictionary | pikepdf.Stream) and "/ByteRange" in value


def is_signed(pdf: "pikepdf.Pdf") -> bool:
    """Whether the document has a digital signature, which any change to the file would break.

    A signature is either an object of its own or stored directly inside its field. The field, in
    turn, may be stored directly inside the form. A field that still awaits a signature is fine.
    """
    import pikepdf

    dictionaries = pikepdf.Dictionary | pikepdf.Stream
    for item in pdf.objects:
        if not isinstance(item, dictionaries):
            continue
        if is_signature(item) or is_signature(item.get("/V")):
            return True
    # Fields and permissions that are not objects of their own.
    waiting = [pdf.Root.get("/AcroForm")]
    permissions = pdf.Root.get("/Perms")
    if isinstance(permissions, pikepdf.Dictionary):
        waiting += [value for _, value in permissions.items()]
    seen = set()
    while waiting:
        item = waiting.pop()
        if not isinstance(item, dictionaries):
            continue
        if item.is_indirect:
            if item.objgen in seen:
                continue
            seen.add(item.objgen)
        if is_signature(item) or is_signature(item.get("/V")):
            return True
        for key in ("/Fields", "/Kids"):
            children = item.get(key)
            if isinstance(children, pikepdf.Array):
                waiting += list(children)
    return False


def save_pages(source: "pikepdf.Pdf", indexes: list[int], target: Path) -> None:
    """Save the given pages as a new document, with their bookmarks, links, layers and form fields.

    Deleting the other pages from the source would not do: bookmarks, links and form fields still
    lead to them, so everything on them would stay in the file, only out of sight.
    """
    import pikepdf

    with pikepdf.new() as result:
        result.add_pages_from(source, indexes)
        _drop_fields_of_other_pages(result)
        # Pages often share one list of fonts and images. Each keeps only what it uses.
        result.remove_unreferenced_resources()
        save_pdf(
            result,
            target,
            min_version=source.pdf_version,
            object_stream_mode=pikepdf.ObjectStreamMode.generate,
        )


def _drop_fields_of_other_pages(pdf: "pikepdf.Pdf") -> None:
    """Remove form fields, with their values, that are not on any page.

    A field comes with its whole family, some of which can belong to pages that were left out.
    Signatures go too: they are not valid for a new document. What they look like stays.
    """
    import pikepdf

    on_pages, tops = set(), []
    for page in pdf.pages:
        annotations = page.obj.get("/Annots")
        for item in annotations if isinstance(annotations, pikepdf.Array) else ():
            if isinstance(item, pikepdf.Dictionary) and item.get("/Subtype") == "/Widget":
                on_pages.add(item.objgen)
                climbed = set()
                while isinstance(parent := item.get("/Parent"), pikepdf.Dictionary):
                    if item.objgen in climbed:
                        raise ToolError("invalid_file")
                    climbed.add(item.objgen)
                    item = parent
                tops.append(item)

    kept: dict[tuple[int, int], bool] = {}

    def keep(field: object) -> bool:
        if not isinstance(field, pikepdf.Dictionary) or not field.is_indirect:
            return False
        if field.objgen not in kept:
            # A field that contains itself is not kept for that reason.
            kept[field.objgen] = False
            if is_signature(field.get("/V")):
                del field["/V"]
            children = field.get("/Kids")
            if isinstance(children, pikepdf.Array):
                field.Kids = pikepdf.Array([child for child in children if keep(child)])
                kept[field.objgen] = len(field.Kids) > 0
            else:
                kept[field.objgen] = field.objgen in on_pages
        return kept[field.objgen]

    for top in tops:
        keep(top)
    form = pdf.Root.get("/AcroForm")
    if isinstance(form, pikepdf.Dictionary):
        fields = form.get("/Fields")
        if isinstance(fields, pikepdf.Array):
            form.Fields = pikepdf.Array([field for field in fields if keep(field)])
        # Whole-document copies of the values, the order of calculation, and "has signatures".
        for key in ("/XFA", "/CO", "/SigFlags"):
            if key in form:
                del form[key]
