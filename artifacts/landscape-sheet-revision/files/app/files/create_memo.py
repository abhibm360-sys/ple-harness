import docx
from docx.shared import Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH

def create_memo():
    doc = docx.Document()

    # Title/Header
    header = doc.add_paragraph()
    header.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = header.add_run("MEMORANDUM")
    run.bold = True
    run.font.size = Pt(16)

    # Memo details
    details = doc.add_paragraph()
    details.add_run("TO: ").bold = True
    details.add_run("Callaway\n")
    details.add_run("FROM: ").bold = True
    details.add_run("Garrett\n")
    details.add_run("DATE: ").bold = True
    details.add_run("10/31/2026\n")
    details.add_run("SUBJECT: ").bold = True
    details.add_run("Resubmittal Schedule for Desert Sage Ranch Phase 3 (DSR Ph3) - L-4 Street Tree Revision")

    # Body
    doc.add_paragraph("We have reviewed the landscape sheets and the Clark County Public Works (CCPW) comments regarding the L-4 street tree requirement. The agency requires the street frontage planting to meet the Title 30 ch. 30.64 standard of one (1) tree per twenty (20) linear feet of street frontage. Based on the 4,160 linear feet of frontage, this requires a total of 208 trees, whereas the current landscape sheets only show 58 trees.")

    doc.add_paragraph("Regarding the 11/30/2026 resubmittal date:", style='List Bullet')
    
    p = doc.add_paragraph()
    p.add_run("We can commit to the 11/30/2026 resubmittal date, provided that the required revisions to the landscape package are completed and delivered to Sundial Engineering by the internal deadline of 11/13/2026.").bold = True

    doc.add_paragraph("To meet this commitment, the following prerequisites must be completed:", style='List Bullet')

    prereqs = [
        "Revision of Landscape Sheets: The landscape consultant (Ocotillo) must revise the L-4 planting plan and the L-1 plant schedule to accommodate the additional 150 trees.",
        "Irrigation Coordination: The increased tree count must be integrated into the irrigation design to ensure adequate coverage and functionality.",
        "Professional Sealing: The revised landscape sheets (L-1 through L-4) must be professionally sealed by the landscape architect.",
        "Comment Response Matrix: The Comment Response Log must be fully updated to address the L-4 requirement and back-checked for accuracy.",
        "Internal Review and Assembly: Sundial Engineering must complete a final quality control review and assemble the complete resubmittal package by 11/13/2026 to allow for transmittal to Yeoman/CCPW by 11/30/2026."
    ]

    for prereq in prereqs:
        doc.add_paragraph(prereq, style='List Bullet')

    doc.add_paragraph("We will continue to monitor the progress of these revisions with Max Braddock.")

    # Signature
    sig = doc.add_paragraph("\n[Signature]\nGarrett")

    doc.save('output/memo_to_Callaway.docx')

if __name__ == "__main__":
    create_memo()
