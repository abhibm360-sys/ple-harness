import docx

doc = docx.Document('Thelbridge_Verification_Memo_Item051_BlockC.docx')
text_all = '\n'.join([p.text for p in doc.paragraphs])

assert 'Adrian Vance' in text_all
assert 'Rahul Nimkar' in text_all
assert 'Rachel Marlbeck' in text_all
assert 'Item 051' in text_all
assert 'Block C' in text_all
assert '0.61' in text_all
assert 'Open' in text_all
assert 'Calloway Braddock' in text_all
assert 'Kelbrook' in text_all

print('All rigorous review checks passed successfully!')
