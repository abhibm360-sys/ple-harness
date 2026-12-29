import docx
import re

def search_all(file_path, pattern):
    doc = docx.Document(file_path)
    results = []
    for i, para in enumerate(doc.paragraphs):
        if re.search(pattern, para.text, re.IGNORECASE):
            results.append((i, para.text))
    for i, table in enumerate(doc.tables):
        for row in table.rows:
            row_text = " | ".join(cell.text.strip() for cell in row.cells)
            if re.search(pattern, row_text, re.IGNORECASE):
                results.append((f"Table {i}", row_text))
    return results

file_path = '/filesystem/Projects/CFDME-2025-041_Ocotillo_WUI/Reports/CFDME-2025-041_Phase1_report_revB.docx'
patterns = ['band', 'accept', 'criteria', 'basis', 'decision', 'Marguerite', 'ambient', 'site', 'resolved-energy', 'resolved-TKE', 'length scale']

for pattern in patterns:
    print(f"\nSearching for '{pattern}':")
    found = search_all(file_path, pattern)
    if not found:
        print("  No matches found.")
    for res in found:
        print(f"  {res}")
