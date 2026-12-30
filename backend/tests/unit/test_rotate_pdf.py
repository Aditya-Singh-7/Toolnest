import io

import pikepdf
import pytest

from app.tools.base import ToolError, ToolLimits
from app.tools.pdf import ran_out_of_memory, select_pages
from app.tools.rotate_pdf import RotateParameters, rotate_pdf
from tests.support import make_inflating_pdf, make_pdf, read_pages
from tests.unit.test_compress_pdf import add_signature_field, edited


@pytest.fixture
def rotate(tmp_path):
    def run(content: bytes, max_pages: int = 100, **parameters: object) -> bytes:
        source, target = tmp_path / "in", tmp_path / "out"
        source.write_bytes(content)
        rotate_pdf(source, target, RotateParameters(**parameters), ToolLimits(max_pages))
        assert source.read_bytes() == content
        return target.read_bytes()

    return run


@pytest.mark.parametrize("angle", [90, 180, 270])
def test_rotates_every_page_by_default(rotate, angle):
    pages = read_pages(rotate(make_pdf((0, 0, 0)), angle=angle))
    assert pages == [(100, angle), (101, angle), (102, angle)]


def test_rotates_only_selected_pages(rotate):
    pages = read_pages(rotate(make_pdf((0,) * 5), angle=90, pages="1, 3-4, 4"))
    assert [rotation for _, rotation in pages] == [90, 0, 90, 90, 0]


def test_adds_to_rotation_inherited_from_the_page_tree(rotate):
    pdf = pikepdf.open(io.BytesIO(make_pdf((0, 0))))
    pdf.Root.Pages.Rotate = 90
    buffer = io.BytesIO()
    pdf.save(buffer)
    with pikepdf.open(io.BytesIO(rotate(buffer.getvalue(), angle=90, pages="1"))) as result:
        first, second = result.pages
        assert first.obj.Rotate == 180
        inherited = second.obj.get("/Rotate", None) or second.obj.Parent.get("/Rotate")
        assert inherited == 90


def test_preserves_content_and_metadata(rotate):
    pdf = pikepdf.open(io.BytesIO(make_pdf((0,))))
    pdf.pages[0].Contents = pdf.make_stream(b"0 0 50 50 re f")
    pdf.docinfo["/Title"] = "My title"
    with pdf.open_outline() as outline:
        outline.root.append(pikepdf.OutlineItem("Chapter", 0))
    buffer = io.BytesIO()
    pdf.save(buffer)
    with pikepdf.open(io.BytesIO(rotate(buffer.getvalue(), angle=90))) as result:
        assert result.pages[0].Contents.read_bytes() == b"0 0 50 50 re f"
        assert str(result.docinfo["/Title"]) == "My title"
        assert [item.title for item in result.open_outline().root] == ["Chapter"]


@pytest.mark.parametrize("user_password", ["secret", ""], ids=["locked", "owner-only"])
def test_protected_files_are_refused(rotate, user_password):
    encryption = pikepdf.Encryption(owner="owner", user=user_password)
    with pytest.raises(ToolError, match="password_protected"):
        rotate(make_pdf((0,), encryption=encryption), angle=90)


@pytest.mark.parametrize(
    ("content", "code"),
    [
        (b"", "invalid_file"),
        (b"%PDF-1.7", "invalid_file"),
        (make_pdf(()), "invalid_file"),
        (make_pdf((0,) * 3)[:-100], "invalid_file"),
        (make_pdf((0,) * 6), "too_many_pages"),
    ],
    ids=["empty", "header-only", "no-pages", "truncated", "too-many-pages"],
)
def test_unusable_files_are_refused(rotate, content, code):
    with pytest.raises(ToolError, match=code):
        rotate(content, max_pages=5, angle=90)


@pytest.mark.parametrize("pages", ["0", "4", "2-9", "3-1"])
def test_invalid_page_selection(pages):
    with pytest.raises(ToolError, match="invalid_pages"):
        select_pages(pages, 3)


def test_harmless_warnings_do_not_fail_a_file(rotate):
    content = make_inflating_pdf(1)
    with pikepdf.open(io.BytesIO(rotate(content, angle=90))) as result:
        assert result.pages[0].obj.Marker.Kept
    # The library repairs a page without resources, and says so.
    rotate(content.replace(b"/Resources<<>>", b" " * 14), angle=90)


@pytest.mark.parametrize("reason", ["std::bad_alloc", "bad allocation"], ids=["linux", "windows"])
def test_content_lost_to_the_memory_limit_is_noticed(reason):
    lost = f"input (offset 250): error decoding stream data for object 4 0: {reason}"
    assert ran_out_of_memory(["input: something harmless", lost])
    assert not ran_out_of_memory(["input: Resources is missing or invalid; repairing"])


@pytest.mark.parametrize("layout", ["own-object", "inside-field", "inside-form", "inside-parent"])
def test_signed_documents_are_refused(rotate, tmp_path, layout):
    content = edited(make_pdf((0,)), lambda pdf: add_signature_field(pdf, layout))
    with pytest.raises(ToolError, match="signed_document"):
        rotate(content, angle=90)
    assert not (tmp_path / "out").exists()


def test_form_that_awaits_a_signature_is_rotated(rotate):
    content = edited(make_pdf((0,)), lambda pdf: add_signature_field(pdf, "empty"))
    result = rotate(content, angle=90)
    assert read_pages(result) == [(100, 90)]
    with pikepdf.open(io.BytesIO(result)) as pdf:
        assert str(pdf.Root.AcroForm.Fields[0].T) == "Signature1"
