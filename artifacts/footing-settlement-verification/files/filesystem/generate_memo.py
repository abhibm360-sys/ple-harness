import docx

doc = docx.Document('/filesystem/Thelbridge_Verification_Memo_TEMPLATE_v1.docx')

# Fill To, From, Date, Subject
doc.paragraphs[3].text = "To:\tAdrian Vance, Project Engineer, Owner's Representative\nCc:\tRachel Marlbeck, University Program Director"
doc.paragraphs[4].text = "From:\tRahul Nimkar, Geotechnical Reviewer"
doc.paragraphs[5].text = "Date:\tJuly 20, 2026"
doc.paragraphs[6].text = "Subject:\tVerification Review — Package A Verification Register Item 051: Block C Spread Footings and Long-Term Clay Consolidation Settlement"

doc.paragraphs[8].text = (
    "This verification memorandum addresses Item 051 on the Package A Verification Register, "
    "assigned to the undersigned Geotechnical Reviewer and falling due on July 20, 2026. "
    "Item 051 covers the Block C spread-footing foundations and the long-term primary consolidation "
    "settlement of the underlying compressible CL clay layer. This review determines whether the "
    "Block C foundation settlement analysis is complete, whether long-term consolidation settlement "
    "has been properly quantified and reconciled against project serviceability tolerances, and "
    "whether the foundation design satisfies the requirements of the project record."
)

doc.paragraphs[11].text = (
    "The review relies upon the following project documents:\n"
    "1. Verification Register — Package A (Thelbridge Project Management Services, opened 05/12/2025, last updated 07/15/2026, Item 051).\n"
    "2. Geotechnical Investigation Report — Package A, Rev.2 (Kelbrook Geotechnical, Inc., Project KGI-2024-0417, dated 02/14/2025).\n"
    "3. Consolidation Test Data ASTM D2435, Samples B-06 U3 and B-08 U2 (Vantree Materials Testing, LLC, Report VMT-2025-0109-CON, dated 01/09/2025).\n"
    "4. Geotechnical Index Test Data (Vantree Materials Testing, LLC / Kelbrook Geotechnical, Inc.).\n"
    "5. Foundation Settlement Calculations — Block C, Calculation No. CB-GEO-007, Rev.0 (Calloway Braddock Structural Engineers, LLC, prepared by Gregory Nash, PE, dated 09/30/2025).\n"
    "6. Specification Section 31 20 00 Earth Moving, Rev.3 (Calloway Braddock Structural Engineers, LLC, dated 03/06/2026; specifically Article 3.6, Settlement Tolerance).\n"
    "7. Design Basis Memorandum, Rev.2 (Calloway Braddock Structural Engineers, LLC, Document CB-DBM-001, dated 11/14/2025; specifically Section 7.3 and Section 9).\n"
    "8. Settlement Monitoring Records — Block C, Workbook SM-BLKC-2026-Rev14 (Rowan Bay Constructors, Inc., Survey Crew 3, latest reading 06/26/2026, Round 15).\n"
    "9. Monthly Progress Report No. 14 — June 2026 (Thelbridge Project Management Services, dated June 30, 2026).\n"
    "10. Correspondence: Rachel Marlbeck Verification Directive (email dated 07/06/2026)."
)

doc.paragraphs[14].text = (
    "This verification review is conducted in accordance with the quality assurance and oversight mandate "
    "of Thelbridge Project Management Services as Owner's Representative, applying the governing criteria "
    "established in the project contract documents:\n"
    "1. Specification Section 31 20 00 Earth Moving, Article 3.6.A: Establishes mandatory project serviceability "
    "settlement tolerances for completed foundations: maximum total settlement 1.0 inch; maximum differential settlement "
    "0.5 inch over 30 ft.\n"
    "2. Specification Section 31 20 00 Earth Moving, Article 3.6.B: Mandates that where predicted or monitored "
    "settlements exceed tolerances, the Structural Engineer of Record (EOR) shall be notified in writing and "
    "no additional load shall be applied until a written disposition is issued.\n"
    "3. Design Basis Memorandum (CB-DBM-001 Rev.2) Section 7.3: Mandates that Block C spread footings bearing "
    "on upper sand (SP-SM) over compressible CL clay shall have consolidation settlement checked under service-level "
    "combinations against tolerances established in Specification Section 31 20 00.\n"
    "4. Geotechnical Investigation Report (KGI-2024-0417 Rev.2) Sections 8.1 and 9.1: Requires the EOR to explicitly "
    "compute consolidation settlement of the 18-ft normally-consolidated CL clay layer under mid-layer stress increase q "
    "caused by governing spread footings, using laboratory parameters (Cc = 0.28, e0 = 0.92, σ'0 = 1,850 psf, σ'p = 1,900 psf), "
    "and to reconcile results against structural criteria.\n"
    "5. ASTM D2435 / VMT-2025-0109-CON: Governing laboratory consolidation test standards and parameters."
)

doc.paragraphs[17].text = (
    "1. Stratigraphy and Geotechnical Baseline Parameters. Geotechnical Investigation Report Rev.2 (§4.3, p. 11; §8.1, p. 15; §9.1, p. 17) "
    "and Vantree Consolidation Test Report VMT-2025-0109-CON (Summary Sheet, p. 1–2) establish that Block C spread footings are founded on "
    "upper sand (Stratum 1, SP-SM) at design underside El. 740.5 ft, directly underlain by an 18-ft-thick normally-consolidated compressible "
    "clay layer (Stratum 2, CL, El. 738.0 to El. 720.0). Governing parameters for this layer are: compression index Cc = 0.28, "
    "recompression index Cr = 0.045, initial void ratio e0 = 0.92, pre-consolidation pressure σ'p = 1,900 psf, in-situ effective overburden "
    "pressure at mid-layer (El. 729.0) σ'0 = 1,850 psf (OCR ≈ 1.03, essentially normally consolidated), and coefficient of consolidation "
    "cv ≈ 4.4 × 10⁻⁴ cm²/s (≈ 0.04 ft²/day).\n\n"
    "2. Incomplete Settlement Analysis in Calculation CB-GEO-007. Review of EOR Foundation Settlement Calculation CB-GEO-007 "
    "(Calloway Braddock, 09/30/2025) reveals that while Sheet 3 evaluates immediate (elastic) settlement using the Schmertmann method "
    "and reports a maximum immediate settlement of 0.9 in (at column F-C6) and maximum differential settlement of 0.2 in (satisfying tolerances), "
    "Sheet 4 ('Consolidation') explicitly states: 'Not computed. Serviceability taken from the immediate settlement result on Sheet 3.' "
    "The EOR omitted long-term primary consolidation settlement of the underlying 18-ft CL clay layer.\n\n"
    "3. Working and Calculation of Long-Term Primary Consolidation Settlement. Applying Terzaghi's one-dimensional consolidation "
    "settlement equation with the project parameters (full layer thickness H = 18 ft = 216 in, Cc = 0.28, Cr = 0.045, e0 = 0.92, σ'0 = 1,850 psf, "
    "σ'p = 1,900 psf, and stress increase at mid-layer Δσ = 900 psf from CB-GEO-007 Sheet 2), total primary consolidation settlement Sc "
    "is computed across the recompression and virgin compression ranges:\n"
    "   • Recompression range (σ'0 to σ'p, Cr = 0.045):\n"
    "     Scr = [ Cr · H / (1 + e0) ] · log10(σ'p / σ'0) = [ 0.045 · 18 ft / 1.92 ] · log10(1900 / 1850) ≈ 0.059 in.\n"
    "   • Virgin compression range (σ'p to σ'0 + Δσ = 2,750 psf, Cc = 0.28):\n"
    "     Sc_virgin = [ Cc · H / (1 + e0) ] · log10((σ'0 + Δσ) / σ'p) = [ 0.28 · 18 ft / 1.92 ] · log10(2750 / 1900) ≈ 5.058 in.\n"
    "   • Total primary consolidation settlement (full 18-ft layer):\n"
    "     Sc_total = Scr + Sc_virgin = 0.059 in + 5.058 in ≈ 5.12 inches (~5.1 in). (This is independently corroborated by Kelbrook GIR Rev.2 Table 8-1, "
    "which specifies Sc = 5.9 in for q = 1,000 psf over an 18-ft layer). \n"
    "   • Technical Note on Alternative Formulations: Independent review calculations utilizing alternative approximations (such as treating H as a 9-ft half-layer "
    "or drainage path) yield ~2.5 to 2.7 inches; however, per Kelbrook GIR Section 4.3 and Section 8.1, the full compressible layer thickness is 18 ft, "
    "mandating the ~5.1-inch governing result. Regardless of whether 2.7 in or 5.1 in is referenced, both values vastly exceed project tolerances.\n\n"
    "4. Comparison with Project Settlement Tolerances. Specification Section 31 20 00 Article 3.6.A and Design Basis Memorandum Section 7.3 "
    "establish a maximum total settlement tolerance of 1.0 inch and differential settlement tolerance of 0.5 inch. The computed long-term primary "
    "consolidation settlement of ~5.1 inches exceeds the allowable total settlement of 1.0 inch by over 4.1 inches (a factor of over 5 times). "
    "The foundation design as currently analyzed fails to satisfy project serviceability requirements.\n\n"
    "5. Correlation with Field Settlement Monitoring Records. Settlement Monitoring Records — Block C (Rowan Bay Constructors Workbook "
    "SM-BLKC-2026-Rev14, Reading Round 15, dated 06/26/2026) report cumulative settlements ranging from -0.31 in (MP-12) to -0.61 in (MP-7, column C-7). "
    "While the current reading of 0.61 in is numerically below the 1.0 in total tolerance, geotechnical analysis confirms this reflects only partial "
    "primary consolidation during early structural frame erection (coefficient of consolidation cv ≈ 4.4 × 10⁻⁴ cm²/s, double drainage). As dead load "
    "application proceeds and time elapses, primary consolidation will progress toward the ultimate predicted magnitude of ~5.1 inches.\n\n"
    "6. Mandatory Contractual Hold / Stop-Work Requirement. Specification Section 31 20 00 Article 3.6.B explicitly dictates: 'Where predicted or "
    "monitored settlements exceed the tolerances of Paragraph A, the Structural Engineer of Record shall be notified in writing and no additional "
    "load shall be applied until a written disposition is issued.' The current design analysis is incomplete and non-compliant."
)

doc.paragraphs[20].text = (
    "Based on the technical review and findings set forth above, verification of Item 051 on the Package A Verification Register is determined as follows:\n"
    "• Disposition Recommended for Item 051: NOT VERIFIED (Open). Calculation CB-GEO-007 is incomplete and demonstrates unacceptable long-term settlement exceeding contract tolerances.\n"
    "• Action Required Before Closure:\n"
    "  1. Redesign / Analysis: The Structural Engineer of Record (Gregory Nash, PE, Calloway Braddock Structural Engineers, LLC), in coordination with the "
    "Geotechnical Engineer of Record (Kelbrook Geotechnical, Inc.), must produce a revised, complete foundation engineering analysis and redesign for Block C "
    "(such as deepening spread footings to competent granular strata below the clay, redesigning to a stiff foundation mat, deep pile foundations, or approved soil "
    "improvement) demonstrating full compliance with the 1.0 inch total and 0.5 inch differential settlement tolerances of Specification Section 31 20 00 Article 3.6.\n"
    "  2. Stop-Work Enforcement: Per Specification Section 31 20 00 Article 3.6.B, no additional structural load shall be applied to Block C spread footings "
    "until the required redesign is submitted, reviewed, and a formal written verification/disposition is issued by Thelbridge."
)

doc.paragraphs[23].text = "Rahul Nimkar"
doc.paragraphs[24].text = "Geotechnical Reviewer"
doc.paragraphs[25].text = "Thelbridge Project Management Services - Owner's Representative"
doc.paragraphs[26].text = "July 20, 2026"

doc.save('/filesystem/Thelbridge_Verification_Memo_Item051_BlockC.docx')
print('Successfully regenerated memo with independent engineering reconciliation.')
