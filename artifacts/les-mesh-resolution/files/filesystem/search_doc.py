import docx

def search_doc(file_path, search_terms):
    doc = docx.Document(file_path)
    
    for i, para in enumerate(doc.paragraphs):
        text = para.text
        for term in search_terms:
            if term.lower() in text.lower():
                print(f"Found '{term}' at paragraph {i}: {text}")

    # Also check tables
    for i, table in enumerate(doc.tables):
        for row in table.rows:
            for cell in row.cells:
                text = cell.text
                for term in search_terms:
                    if term.lower() in text.lower():
                        print(f"Found '{term}' in table {i}, cell: {text}")

search_doc('/filesystem/Projects/CFDME-2025-041_Ocotillo_WUI/Reports/CFDME-2025-041_Phase1_report_revB.docx', ['Verification', 'Resolution', 'band', 'acceptance', 'resolved-energy', 'ambient', 'plume'])
