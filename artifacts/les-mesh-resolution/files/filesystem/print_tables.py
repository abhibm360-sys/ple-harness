import docx

def print_tables(file_path):
    doc = docx.Document(file_path)
    for i, table in enumerate(doc.tables):
        print(f"--- Table {i} ---")
        for row in table.rows:
            print(" | ".join(cell.text.strip() for cell in row.cells))

print_tables('/filesystem/Projects/CFDME-2025-041_Ocotillo_WUI/Reports/CFDME-2025-041_Phase1_report_revB.docx')
