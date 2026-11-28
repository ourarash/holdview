"""Validate explicit reviewer judgments; never infer disagreement from a heading."""
import json
import re


def decision_contexts(answer, allowed_tickers):
    blocks=list(re.finditer(r'```holdview-evidence\s*\n(.*?)```',answer,re.S))
    if len(blocks)!=1:
        return [], []
    prose=answer[:blocks[0].start()]+answer[blocks[0].end():]
    try:
        payload=json.loads(blocks[0][1])
        rows=payload.get('decision_contexts',[])
        if not isinstance(rows,list) or len(rows)>10:
            raise ValueError('this needs at most ten decision assessments')
    except (ValueError,TypeError,AttributeError) as exc:
        return [], ['Decision-impact assessment not used: '+str(exc)]
    accepted,notes,seen=[],[],set()
    for row in rows:
        try:
            ticker=row['ticker']
            if ticker not in allowed_tickers or ticker in seen:
                raise ValueError('this needs one assessment per supplied ticker')
            close,disagree=row.get('close_call'),row.get('disagreement')
            if type(close) not in {bool,type(None)} or type(disagree) not in {bool,type(None)}:
                raise ValueError('close_call and disagreement must be true, false or null')
            basis=row.get('basis','')
            if not isinstance(basis,str) or len(basis)>1400:
                raise ValueError('this needs a short exact passage from the review')
            if close is True or disagree is True:
                if not basis.strip() or ' '.join(basis.split()) not in ' '.join(prose.split()):
                    raise ValueError('the decision-impact passage was not found in the review')
            accepted.append({'ticker':ticker,'close_call':close,'disagreement':disagree,'basis':basis,'assessed_by':'review synthesis'})
            seen.add(ticker)
        except (ValueError,TypeError,KeyError) as exc:
            notes.append('Decision-impact assessment not used: '+str(exc))
    return accepted,notes
