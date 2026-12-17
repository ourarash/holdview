import pytest

from holdview.files import create_note,rename_file
from holdview.research import save_edit,upload_pdf
from holdview.store import digest
from holdview.demo import sample_pdf


def test_note_creation_edit_conflict_rename_and_original_history(store):
    path=create_note(store,'thesis.md','# Thesis\n\nOriginal wording.\n')['path']
    old=store.path(path).read_text()
    save_edit(store,path,old+'\nMore evidence.\n',digest(old))
    with pytest.raises(ValueError,match='changed'):rename_file(store,path,'renamed.md',digest(old))
    content=store.path(path).read_bytes()
    renamed=rename_file(store,path,'renamed.md',digest(content))['path']
    assert renamed=='notes/renamed.md' and not store.path(path).exists()
    assert store.path(renamed).read_bytes()==content
    assert store.records('reviews')[0]['original']==path
    assert any(f['path']==renamed and f['editable'] for f in store.files())
    with pytest.raises(ValueError,match='already exists'):create_note(store,'renamed.md')
    with pytest.raises(ValueError,match='filename'):create_note(store,'../escape.md')
    # A name typed without an extension becomes a Markdown note; other extensions are still refused.
    assert create_note(store,'Audit note')['path']=='notes/Audit note.md'
    with pytest.raises(ValueError,match='filename'):create_note(store,'sheet.csv')


def test_report_rename_keeps_original_identity_and_policy_has_fixed_role(store):
    original=sample_pdf();report=upload_pdf(store,'report.pdf',original)
    rename_file(store,report['path'],'Clear report title',report['hash'])
    assert store.rows('research/index.csv')[0]['name']=='Clear report title.pdf'
    assert store.path(report['path']).read_bytes()==original
    assert upload_pdf(store,'other.pdf',original)['duplicate']
    with pytest.raises(ValueError,match='fixed workspace role'):
        rename_file(store,'AGENTS.md','renamed.md',digest(store.path('AGENTS.md').read_bytes()))
    with pytest.raises(ValueError,match='Only policy'):
        save_edit(store,'journal/decisions.csv','changed','')


def test_plain_text_notes_are_editable_and_available_as_context(store):
    from holdview.research import attach_context
    path=create_note(store,'notes.txt','A plain-text note\n')['path']
    save_edit(store,path,'Revised note\n',digest('A plain-text note\n'))
    assert attach_context(store,[{'path':path}])[0]['text']=='Revised note\n'
def test_saved_record_cache_invalidates_and_does_not_share_mutable_metadata(tmp_path):
    from holdview.store import read_record, markdown_record
    path=tmp_path/'saved.md'
    path.write_text(markdown_record({'nested':{'value':1}},'Original'))
    first,_=read_record(path)
    first['nested']['value']=999
    assert read_record(path)[0]['nested']['value']==1
    path.write_text(markdown_record({'nested':{'value':2}},'Updated'))
    meta,body=read_record(path)
    assert meta['nested']['value']==2 and body.strip()=='Updated'
