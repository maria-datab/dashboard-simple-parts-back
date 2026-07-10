import base64
import os
import tempfile
from pathlib import Path

import ezdxf

from boundary_detection import apply_curve_join_to_document
from dxf_serializer import write_unassigned_dxf


def _modelspace_entities(doc):
    return list(doc.modelspace())


def _entity_types(doc):
    return [entity.dxftype() for entity in _modelspace_entities(doc)]


def _doc_to_b64(doc) -> str:
    fd, path = tempfile.mkstemp(suffix=".dxf")
    os.close(fd)
    try:
        doc.saveas(path)
        return base64.b64encode(Path(path).read_bytes()).decode("ascii")
    finally:
        if os.path.exists(path):
            os.unlink(path)


def _make_closed_rectangle_doc():
    doc = ezdxf.new("R2010")
    msp = doc.modelspace()
    points = [(0, 0), (100, 0), (100, 50), (0, 50)]
    for start, end in zip(points, points[1:] + points[:1]):
        msp.add_line(start, end)
    return doc


def _make_open_chain_doc():
    doc = ezdxf.new("R2010")
    msp = doc.modelspace()
    msp.add_line((0, 0), (50, 0))
    msp.add_line((50, 0), (100, 25))
    return doc


def _make_mixed_doc():
    doc = ezdxf.new("R2010")
    msp = doc.modelspace()
    msp.add_circle((200, 200), radius=30)
    msp.add_line((0, 0), (40, 0))
    msp.add_line((40, 0), (40, 30))
    msp.add_text("keep-me", dxfattribs={"insert": (10, 80), "height": 5})
    return doc


def test_join_closed_rectangle_into_single_lwpolyline():
    doc = _make_closed_rectangle_doc()
    joined = apply_curve_join_to_document(doc)

    assert joined == 1
    curve_entities = [
        entity for entity in _modelspace_entities(doc) if entity.dxftype() != "TEXT"
    ]
    assert len(curve_entities) == 1
    assert curve_entities[0].dxftype() == "LWPOLYLINE"
    assert curve_entities[0].closed is True


def test_join_open_chain_into_single_lwpolyline():
    doc = _make_open_chain_doc()
    joined = apply_curve_join_to_document(doc)

    assert joined == 1
    curve_entities = _modelspace_entities(doc)
    assert len(curve_entities) == 1
    assert curve_entities[0].dxftype() == "LWPOLYLINE"
    assert curve_entities[0].closed is False


def test_preserves_native_circle_and_text():
    doc = _make_mixed_doc()
    joined = apply_curve_join_to_document(doc)

    assert joined == 1
    assert _entity_types(doc).count("CIRCLE") == 1
    assert _entity_types(doc).count("TEXT") == 1
    assert _entity_types(doc).count("LWPOLYLINE") == 1
    assert _entity_types(doc).count("LINE") == 0


def test_write_unassigned_dxf_applies_join_before_save():
    doc = _make_closed_rectangle_doc()
    b64 = _doc_to_b64(doc)

    fd, output_path = tempfile.mkstemp(suffix=".dxf")
    os.close(fd)
    try:
        assert write_unassigned_dxf(b64, output_path) is True
        saved = ezdxf.readfile(output_path)
        curve_entities = [
            entity for entity in saved.modelspace() if entity.dxftype() != "TEXT"
        ]
        assert len(curve_entities) == 1
        assert curve_entities[0].dxftype() == "LWPOLYLINE"
        assert curve_entities[0].closed is True
    finally:
        if os.path.exists(output_path):
            os.unlink(output_path)
