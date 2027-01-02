import docx
import os

path = '/filesystem/Thelbridge_Verification_Memo_Item051_BlockC.docx'
assert os.path.exists(path), 'Deliverable file does not exist!'

doc = docx.Document(path)
full_text = '\n'.join([p.text for p in doc.paragraphs])

print('Checking deliverable contents...')

# Check To, From, Cc, Subject
assert 'Adrian Vance' in full_text, 'Missing Adrian Vance'
assert 'Rahul Nimkar' in full_text, 'Missing Rahul Nimkar'
assert 'Rachel Marlbeck' in full_text, 'Missing Rachel Marlbeck'

# Check sections
assert '1.  PURPOSE' in full_text
assert '2.  DOCUMENTS REVIEWED' in full_text
assert '3.  BASIS OF REVIEW' in full_text
assert '4.  FINDINGS' in full_text
assert '5.  CONCLUSION AND RECOMMENDATION' in full_text

# Check key technical parameters and findings
assert '051' in full_text
assert 'Block C' in full_text
assert 'CB-GEO-007' in full_text
assert '0.28' in full_text
assert '0.92' in full_text
assert '1,900' in full_text or '1900' in full_text
assert '900' in full_text
assert '1.0' in full_text
assert '0.5' in full_text
assert '5.1' in full_text or '5.117' in full_text
assert '0.61' in full_text
assert '06/26/2026' in full_text
assert 'NOT VERIFIED' in full_text
assert 'Gregory Nash' in full_text
assert 'Calloway Braddock' in full_text

print('All validation checks passed successfully!')
