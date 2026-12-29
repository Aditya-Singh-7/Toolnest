"""Extract PDF Pages and Delete PDF Pages: the right pages, and nothing of the others."""

import io

import pikepdf
import pytest
from pikepdf import Array, Dictionary, Name

from app.tools.base import ToolError, ToolLimits
from app.tools.delete_pages import DELETE_PAGES
from app.tools.extract_pages import EXTRACT_PAGES
from tests.support import make_pdf, read_pages

TOOLS = pytest.mark.parametrize("tool", [EXTRACT_PAGES, DELETE_PAGES], ids=lambda tool: tool.id)
PAGES = 4


@pytest.fixture
def process(tmp_path):
    def run(tool, content: bytes, pages: str, max_pages: int = 100) -> bytes:
        source, target = tmp_path / "in", tmp_path / "out"
        source.write_bytes(content)
        tool.process(source, target, tool.parameters(pages=pages), ToolLimits(max_pages))
        assert source.read_bytes() == content
        return target.read_bytes()

    return run


@pytest.fixture
def keep(process):
    """Keep the given pages, by extracting them or by deleting the others."""

    def run(tool, content: bytes, *numbers: int) -> bytes:
        chosen = numbers
        if tool is DELETE_PAGES:
            chosen = [number for number in range(1, PAGES + 1) if number not in numbers]
        return process(tool, content, ", ".join(map(str, chosen)))

    return run


def saved(pdf: pikepdf.Pdf) -> bytes:
    buffer = io.BytesIO()
    pdf.save(buffer)
    return buffer.getvalue()


def make_marked_pdf() -> bytes:
    """Four connected pages. Everything that belongs to one page contains MARK and its number."""
    pdf = pikepdf.new()
    for number in range(1, PAGES + 1):
        pdf.add_blank_page(page_size=(100 + number, 200))
    pages = [page.obj for page in pdf.pages]

    def drawing(text: str) -> pikepdf.Object:
        box = Array([0, 0, 9, 9])
        return pdf.make_stream(text.encode(), Type=Name.XObject, Subtype=Name.Form, BBox=box)

    def widget(page, **entries) -> pikepdf.Object:
        area = Array([0, 0, 9, 9])
        return pdf.make_indirect(
            Dictionary(Type=Name.Annot, Subtype=Name.Widget, Rect=area, P=page, **entries)
        )

    # One list of images for all pages, inherited from the page tree.
    images = {f"/I{number}": drawing(f"MARK{number} image") for number in range(1, PAGES + 1)}
    pdf.Root.Pages.Resources = pdf.make_indirect(Dictionary(XObject=Dictionary(images)))
    # One field on every page, and a group with one field for each page.
    shared = pdf.make_indirect(Dictionary(FT=Name.Tx, T="shared", V="same"))
    group = pdf.make_indirect(Dictionary(T="group"))
    shown, grouped, single = [], [], []
    for number, page in enumerate(pages, 1):
        del page["/Resources"]
        page.Contents = pdf.make_stream(f"/I{number} Do % MARK{number}".encode())
        appearance = Dictionary(N=drawing(f"MARK{number} appearance"))
        shown.append(widget(page, Parent=shared, AP=appearance))
        value = f"MARK{number} value"
        grouped.append(widget(page, Parent=group, FT=Name.Tx, T=f"g{number}", V=value))
        single.append(widget(page, FT=Name.Tx, T=f"s{number}", V=value))
        note = pdf.make_indirect(
            Dictionary(Type=Name.Annot, Subtype=Name.Text, Contents=f"MARK{number} note", P=page)
        )
        links = [
            Dictionary(Type=Name.Annot, Subtype=Name.Link, Dest=Array([other, Name.Fit]))
            for other in pages
        ]
        page.Annots = Array([shown[-1], grouped[-1], single[-1], note, *links])
    shared.Kids, group.Kids = Array(shown), Array(grouped)
    pdf.Root.AcroForm = Dictionary(
        Fields=Array([shared, group, *single]),
        CO=Array(single),
        XFA=pdf.make_stream(b"MARK1 MARK2 MARK3 MARK4 copy of all values"),
    )
    pdf.Root.StructTreeRoot = pdf.make_indirect(
        Dictionary(
            K=Array(
                [Dictionary(S=Name.P, Pg=p, Alt=f"MARK{n} alt") for n, p in enumerate(pages, 1)]
            )
        )
    )
    with pdf.open_outline() as outline:
        for number in range(1, PAGES + 1):
            outline.root.append(pikepdf.OutlineItem(f"MARK{number} bookmark", number - 1))
    return saved(pdf)


def marks_in(content: bytes) -> dict[str, set[str]]:
    """Which pages' marks are anywhere in the file, also in objects that nothing leads to."""
    found: dict[str, set[str]] = {"": set()}
    with pikepdf.open(io.BytesIO(content)) as pdf:
        for item in pdf.objects:
            if not isinstance(item, pikepdf.Object):
                continue
            text = repr(item)
            if isinstance(item, pikepdf.Stream):
                text = repr(dict(item.items())) + item.read_bytes().decode("latin-1")
            else:
                text += item.unparse(resolved=True).decode("latin-1")
            for number in "12345":
                if f"MARK{number}" in text:
                    found[""].add(number)
                    for kind in ("image", "appearance", "value", "note", "alt", "bookmark"):
                        if f"MARK{number} {kind}" in text:
                            found.setdefault(kind, set()).add(number)
    return found


def test_the_marks_can_be_found():
    everything = {"1", "2", "3", "4"}
    kinds = ("", "image", "appearance", "value", "note", "alt", "bookmark")
    assert marks_in(make_marked_pdf()) == dict.fromkeys(kinds, everything)


@TOOLS
@pytest.mark.parametrize("numbers", [(1,), (1, 4), (2, 3), (4,), (1, 2, 3)], ids=str)
def test_nothing_of_the_other_pages_stays_in_the_file(keep, tool, numbers):
    result = keep(tool, make_marked_pdf(), *numbers)
    kept = {str(number) for number in numbers}
    kinds = ("", "image", "appearance", "value", "note", "bookmark")
    assert marks_in(result) == dict.fromkeys(kinds, kept)
    assert read_pages(result) == [(100 + number, 0) for number in numbers]


@TOOLS
def test_links_bookmarks_and_fields_of_the_kept_pages_work(keep, tool):
    with pikepdf.open(io.BytesIO(keep(tool, make_marked_pdf(), 1, 4))) as pdf:
        pages = [page.obj.objgen for page in pdf.pages]
        with pdf.open_outline() as outline:
            assert [item.title for item in outline.root] == ["MARK1 bookmark", "MARK4 bookmark"]
            assert [item.destination[0].objgen for item in outline.root] == pages
        for page in pdf.pages:
            links = [item.Dest[0] for item in page.obj.Annots if item.Subtype == Name.Link]
            targets = [link.objgen for link in links if isinstance(link, Dictionary)]
            assert targets == pages, "links to the other pages lead nowhere"
        # Every field that is left has a place on a page, and every place belongs to a field.
        widgets = {
            item.objgen
            for page in pdf.pages
            for item in page.obj.Annots
            if item.Subtype == Name.Widget
        }
        reached, waiting = set(), list(pdf.Root.AcroForm.Fields)
        while waiting:
            field = waiting.pop()
            if "/Kids" in field:
                waiting += list(field.Kids)
            else:
                reached.add(field.objgen)
        assert reached == widgets and len(widgets) == 6


@TOOLS
def test_pages_keep_their_order_content_size_and_rotation(keep, tool):
    with pikepdf.open(io.BytesIO(make_pdf((0, 90, 180, 270)))) as pdf:
        # Inherited, so it is not stored on the pages themselves.
        pdf.Root.Pages.CropBox = Array([0, 0, 50, 60])
        content = saved(pdf)
    result = keep(tool, content, 4, 2)
    assert read_pages(result) == [(101, 90), (103, 270)]
    with pikepdf.open(io.BytesIO(result)) as pdf:
        assert [[int(v) for v in page.cropbox] for page in pdf.pages] == [[0, 0, 50, 60]] * 2


@TOOLS
@pytest.mark.parametrize("layout", ["own-object", "inside-field"])
def test_signatures_are_not_carried_into_the_new_document(keep, tool, layout):
    with pikepdf.open(io.BytesIO(make_marked_pdf())) as pdf:
        signature = Dictionary(Type=Name.Sig, ByteRange=Array([0, 1, 2, 3]), Contents=b"x")
        field = pdf.Root.AcroForm.Fields[2]
        field.FT = Name.Sig
        field.V = pdf.make_indirect(signature) if layout == "own-object" else signature
        pdf.Root.AcroForm.SigFlags = 3
        content = saved(pdf)
    with pikepdf.open(io.BytesIO(keep(tool, content, 1, 2))) as pdf:
        assert not any("ByteRange" in repr(item) for item in pdf.objects)
        assert "/SigFlags" not in pdf.Root.AcroForm


@TOOLS
# pikepdf points out fields that belong to no form, which is what these files are about.
@pytest.mark.filterwarnings("ignore::pikepdf.PageCopyWarning")
@pytest.mark.parametrize("problem", ["loop", "form-is-a-number", "fields-is-a-number", "no-form"])
def test_odd_forms_do_not_leak_or_hang(keep, tool, problem):
    with pikepdf.open(io.BytesIO(make_marked_pdf())) as pdf:
        form = pdf.Root.AcroForm
        if problem == "loop":
            form.Fields[1].Kids.append(form.Fields[1])
        elif problem == "form-is-a-number":
            pdf.Root.AcroForm = 5
        elif problem == "fields-is-a-number":
            form.Fields = 5
        else:
            del pdf.Root["/AcroForm"]
        content = saved(pdf)
    result = keep(tool, content, 1, 4)
    assert marks_in(result)[""] == {"1", "4"}
    assert len(read_pages(result)) == 2


def test_extracting_selects_each_page_once_in_document_order(process):
    result = process(EXTRACT_PAGES, make_pdf((0,) * 5), "5, 1-2, 2")
    assert [width for width, _ in read_pages(result)] == [100, 101, 104]


def test_deleting_every_page_is_refused(process):
    with pytest.raises(ToolError, match="no_pages_left"):
        process(DELETE_PAGES, make_pdf((0,) * 3), "1-2, 3")


def test_every_second_page_of_the_longest_document(process):
    pages = ", ".join(map(str, range(1, 501, 2)))
    for tool in (EXTRACT_PAGES, DELETE_PAGES):
        assert len(read_pages(process(tool, make_pdf((0,) * 500), pages, max_pages=500))) == 250


@TOOLS
@pytest.mark.parametrize("pages", ["0", "5", "3-1", "2-9"])
def test_pages_that_do_not_exist_are_refused(process, tool, pages):
    with pytest.raises(ToolError, match="invalid_pages"):
        process(tool, make_pdf((0,) * 4), pages)


@TOOLS
@pytest.mark.parametrize(
    ("content", "code"),
    [
        (b"", "invalid_file"),
        (make_pdf(()), "invalid_file"),
        (make_pdf((0,) * 3)[:-100], "invalid_file"),
        (make_pdf((0,) * 6), "too_many_pages"),
        (make_pdf((0,), encryption=pikepdf.Encryption(owner="o", user="u")), "password_protected"),
        (make_pdf((0,), encryption=pikepdf.Encryption(owner="o", user="")), "password_protected"),
    ],
    ids=["empty", "no-pages", "truncated", "too-many-pages", "locked", "owner-only"],
)
def test_unusable_files_are_refused(process, tool, content, code):
    with pytest.raises(ToolError, match=code):
        process(tool, content, "1", max_pages=5)


@TOOLS
def test_content_lost_to_the_memory_limit_is_noticed_in_the_source(keep, tool, monkeypatch):
    """The pages are read from one document and written by another. Both can lose content."""
    lost = "input (offset 250): error decoding stream data for object 4 0: std::bad_alloc"
    real = pikepdf.Pdf.get_warnings
    monkeypatch.setattr(
        pikepdf.Pdf, "get_warnings", lambda pdf: real(pdf) + ([lost] if pdf.filename else [])
    )
    with pytest.raises(ToolError, match="processing_failed"):
        keep(tool, make_pdf((0,) * 4), 1)


@TOOLS
@pytest.mark.parametrize(
    "parameters", [{}, {"pages": None}, {"pages": ""}, {"pages": "a"}, {"pages": "1", "angle": 90}]
)
def test_invalid_settings_are_refused(pipeline, tool, parameters):
    uploaded = pipeline.upload().json()["data"]
    headers = {"X-Access-Token": uploaded["access_token"]}
    response = pipeline.create(uploaded["file_id"], headers, tool.id, **parameters)
    assert (response.status_code, response.json()["error"]["code"]) == (422, "validation_error")
