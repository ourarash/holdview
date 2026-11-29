import io
import json

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject

from holdview.demo import sample_pdf
from holdview.research import upload_pdf
from holdview.review_presentation import presentation, statement
from holdview.store import markdown_record


TEXT='STATEMENTS OF CASH FLOWS For the Three Months Ended June 30, 2026 and 2025 (in millions) Net income $ 12 Net cash provided by operating activities 1,201.25 900 Capital expenditures (1,500.5) (800) Increase in deferred revenues from customer prepayments with significant financing component 100 80'


def test_cashflow_uses_exact_same_column_figures_and_never_guesses_missing_values():
    result=statement(TEXT)
    assert result['operating']=='1201250000.00'
    assert result['spending']=='1500500000.0'
    assert result['free_cash_flow']=='-299250000.00'
    assert result['customer_prepayments']=='100000000'
    assert statement(TEXT.replace('(in millions)','')) is None
    assert statement(TEXT.replace('(1,500.5)','1,500.5')) is None
    assert statement(TEXT.replace('Capital expenditures','Unknown outflow')) is None
    assert statement(TEXT.replace('June 30, 2026','date unknown')) is None


def test_cashflow_diagram_requires_a_cited_unchanged_source(store):
    writer=PdfWriter(clone_from=io.BytesIO(sample_pdf()))
    stream=DecodedStreamObject();stream.set_data(('BT /F1 10 Tf 20 760 Td ('+TEXT.replace('(','\\(').replace(')','\\)')+') Tj ET').encode())
    writer.pages[0][NameObject('/Contents')]=writer._add_object(stream)
    output=io.BytesIO();writer.write(output)
    report=upload_pdf(store,'Cash-flow statement.pdf',output.getvalue(),tickers='TEST')
    pack={'attachments':[{'path':report['path'],'hash':report['hash']}]}
    store.write('reviews/evidence-cash.md',markdown_record({},'# Saved facts\n\n```json\n'+json.dumps(pack)+'\n```'))
    path='reviews/review-TEST-cash.md'
    store.write(path,markdown_record({'kind':'review','evidence':'reviews/evidence-cash.md'},'[Cash flows](<'+report['path']+'#page=1>)'))
    assert presentation(store,path)['cash_flow']['free_cash_flow']=='-299250000.00'
    store.path(report['path']).write_bytes(sample_pdf())
    assert presentation(store,path)['cash_flow'] is None
