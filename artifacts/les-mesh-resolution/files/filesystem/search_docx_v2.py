import docx

def search_docx(file_path, keywords):
    doc = docx.Document(file_path)
    results = []
    for i, para in enumerate(doc.paragraphs):
        text = para.text
        for kw in keywords:
            if kw.lower() in text.lower():
                results.append((i, text))
    return results

file_path = '/filesystem/Projects/CFDME-2025-041_Ocotillo_WUI/Reports/CFDME-2025-041_Phase1_report_revB.docx'
keywords = ['resolution', 'plume', 'length scale', 'energy', 'ambient', 'acceptance', 'cell size', 'dx', 'index']

found = search_docx(file_path, keywords)
for idx, text in found:
    print(f"Para {idx}: {text}")
