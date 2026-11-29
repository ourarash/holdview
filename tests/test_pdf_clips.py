import base64
import io

import pytest
from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject, RectangleObject

from holdview.pdf_clips import preview, save, get, undo
from holdview.research import upload_pdf
from holdview.store import digest


def source(store, rotation=0, crop=False):
    writer = PdfWriter(); page = writer.add_blank_page(width=300, height=200)
    stream = DecodedStreamObject()
    stream.set_data(b'1 0 0 rg 0 100 300 100 re f 0 0 1 rg 0 0 300 100 re f')
    page[NameObject('/Contents')] = writer._add_object(stream)
    if rotation: page.rotate(rotation)
    if crop: page.cropbox = RectangleObject([50, 0, 250, 200])
    output = io.BytesIO(); writer.write(output)
    return upload_pdf(store, 'TEST - source figure.pdf', output.getvalue(), tickers='TEST')


def request(row, rotation=0, crop=False):
    width, height = (200 if crop else 300), 200
    if rotation in (90, 270): width, height = height, width
    return {'path': row['path'], 'hash': row['hash'], 'page': 1, 'rect': [.1, .1, .3, .3],
            'geometry': {'width': width, 'height': height, 'rotation': rotation}}


@pytest.mark.parametrize('rotation,crop,expected', [(0, False, (255, 0, 0)), (90, False, (0, 0, 255)), (180, False, (0, 0, 255)), (270, False, (255, 0, 0)), (0, True, (255, 0, 0)), (90, True, (0, 0, 255))])
def test_clip_coordinates_follow_displayed_page_rotation_and_cropbox(store, rotation, crop, expected):
    row = source(store, rotation, crop); data = request(row, rotation, crop)
    result = preview(store, data)
    image = Image.open(io.BytesIO(base64.b64decode(result['preview'].split(',')[1])))
    assert image.getpixel((image.width // 2, image.height // 2)) == expected
    assert not store.path('research/clips').exists()  # Preview never writes.
    saved = save(store, {**data, 'preview_id': result['id']})
    assert get(store, saved['id'])['source_matches']
    assert get(store, saved['id'], image=True) == base64.b64decode(result['preview'].split(',')[1])
    assert digest(store.path(row['path']).read_bytes()) == row['hash']


def test_clips_preserve_brief_edits_and_original_bytes_with_guarded_undo(store):
    row = source(store); data = request(row); shown = preview(store, data)
    old = '# TEST\n\nMy original thesis.\n'; store.write('briefs/TEST.md', old)
    args = {**data, 'preview_id': shown['id'], 'ticker': 'TEST', 'caption': 'What the source reports', 'brief_hash': digest(old)}
    result = save(store, args)
    text = store.path(result['path']).read_text()
    assert old.rstrip() in text and row['path'].replace(' ', '%20') in text and result['id'] in text
    assert 'p. 1' in text
    with pytest.raises(ValueError, match='brief changed'): save(store, args)
    save(store, {**args, 'brief_hash': digest(text)})  # Same crop is never duplicated.
    assert store.path(result['path']).read_text().count('![') == 1
    store.write(result['path'], text + '\nLater edit')
    with pytest.raises(ValueError, match='file changed'): undo(store, result)
    store.write(result['path'], text)
    undo(store, result)
    assert store.path(result['path']).read_text() == old
    # The archived image remains inspectable when the PDF has changed.
    store.path(row['path']).write_bytes(b'changed source')
    assert not get(store, result['id'])['source_matches']
    assert get(store, result['id'], image=True).startswith(b'\x89PNG')
    with pytest.raises(ValueError, match='source PDF changed'): preview(store, data)


@pytest.mark.parametrize('change', [{'rect': [0, 0, float('nan'), 1]}, {'rect': [0, 0, 2, 1]}, {'rect': [0, 0, .001, .1]}, {'page': 0}, {'page': True}, {'geometry': {'width': 200, 'height': 300, 'rotation': 0}}, {'hash': ''}])
def test_clip_rejects_unsafe_or_ambiguous_regions(store, change):
    row = source(store)
    with pytest.raises(ValueError): preview(store, {**request(row), **change})


def test_save_needs_same_preview_and_registered_source(store):
    row = source(store); data = request(row)
    with pytest.raises(ValueError, match='Preview this exact'): save(store, {**data, 'preview_id': 'wrong'})
    store.write('notes/other.pdf', 'not a PDF')
    with pytest.raises(ValueError, match='research library'): preview(store, {**data, 'path': 'notes/other.pdf'})
    with pytest.raises(ValueError): get(store, '../index')


def test_clip_source_survives_file_aliases_and_detects_changed_archive(store):
    import json
    from holdview.file_organization import apply, preview as organize_preview
    row = source(store)
    old_path = row['path']
    legacy = 'research/abcdefabcdef-Old.pdf'
    store.path(old_path).rename(store.path(legacy))
    row['path'] = legacy
    store.put_rows('research/index.csv', [row])
    plan = organize_preview(store); apply(store, plan['signature'])
    data = request(row); shown = preview(store, data)
    result = save(store, {**data, 'preview_id': shown['id']})
    info = get(store, result['id'])
    assert info['source_path'] == legacy and info['source_location'] != legacy
    assert info['source_matches']
    metadata = store.path(f'research/clips/{result["id"]}.json')
    saved = json.loads(metadata.read_text()); saved['page'] = 2
    metadata.write_text(json.dumps(saved))
    with pytest.raises(ValueError, match='page or region changed'): get(store, result['id'])
