import docx

doc = docx.Document('./Thelbridge_Verification_Memo_TEMPLATE_v1.docx')

doc.paragraphs[3].text = "To:\tAdrian Vance, Project Engineer\nCc:\tRachel Marlbeck, University Program Director, Thornbury State University"
doc.paragraphs[4].text = "From:\tRahul Nimkar, Geotechnical Reviewer"
doc.paragraphs[5].text = "Date:\t07/20/2026"
doc.paragraphs[6].text = "Subject:\tVerification Memorandum — Package A Verification Register Item 051: Block C Spread Footing Foundations and Long-Term Clay Settlement"

doc.paragraphs[8].text = (
    "This verification memorandum addresses Item 051 on the Package A Review Comment and Verification Register "
    "for the Birchwood Village Expansion Program. Item 051 covers the Block C spread-footing foundations and the "
    "long-term settlement of the compressible CL clay stratum beneath them. The purpose of this review is to determine "
    "whether the spread-footing foundations and settlement analyses are complete, correct, and fully reconciled against "
    "project serviceability tolerances (1.0 in total settlement / 0.5 in differential settlement), to evaluate the "
    "discrepancies between geotechnical design warnings and structural calculation omissions, and to correlate "
    "analytical predictions with the field settlement monitoring data of record (0.61 in cumulative settlement as of "
    "the 06/26/2026 reading round)."
)

doc.paragraphs[11].text = (
    "1. Geotechnical Investigation Report, Package A, Rev. 2 (KGI-2024-0417 Rev.2, Kelbrook Geotechnical, Inc., 02/14/2025).\n"
    "2. Laboratory Consolidation Test Report (VMT-2025-0109-CON, Vantree Materials Testing, LLC, 01/09/2025).\n"
    "3. Structural Calculation CB-GEO-007, \"Block C Spread Footing Settlement\" (CB-GEO-007, Calloway Braddock Structural Engineers, LLC, 09/30/2025).\n"
    "4. Thelbridge Review Comment and Verification Register — Package A (Thelbridge_Verification_Register_PkgA.xlsx, last updated 07/15/2026).\n"
    "5. Specification Section 31 20 00, \"Earth Moving\" (Rev. 3, 03/15/2025), Article 3.6 (Settlement Monitoring).\n"
    "6. Settlement Monitoring Records — Block C (Settlement_Monitoring_BlockC.xlsx, Rowan Bay Survey Crew 3, reading series through 06/26/2026).\n"
    "7. Geotechnical Laboratory Index Test Data (Geotech_Index_Test_Data.xlsx, Vantree Materials Testing, LLC, 01/09/2025).\n"
    "8. Design Basis Memorandum Rev. 2 (Design_Basis_Memorandum_Rev2.pdf, Calloway Braddock / Thelbridge, 06/12/2025).\n"
    "9. Monthly Progress Report No. 14 — June 2026 (Thelbridge Project Management Services, issued 07/06/2026).\n"
    "10. Progress Meeting Minutes No. 26 (Thelbridge Project Management Services, issued 07/10/2026)."
)

doc.paragraphs[14].text = (
    "1. Owner's Basis of Design Memorandum Rev. 2 and Specification Section 31 20 00 Article 3.6 establish the serviceability settlement "
    "criteria for Block C spread-footing foundations: Maximum total settlement <= 1.0 in; Maximum differential settlement between adjacent "
    "columns <= 0.5 in; Angular distortion <= 1/500 (AISC Design Guide 3 / Bjerrum limits).\n"
    "2. Subsurface Stratigraphy and Geotechnical Parameters: Stratum 2 compressible CL clay aquitard extends from El. 738.0 to El. 720.0 "
    "(layer thickness H = 18 ft). Governing soil parameters established from Vantree Report VMT-2025-0109-CON and Kelbrook GIR Rev.2: "
    "compression index Cc = 0.28, recompression index Cr = 0.045, initial void ratio e0 = 0.92, preconsolidation pressure sigma'_p = 1,900 psf, "
    "in-situ effective overburden pressure at mid-layer (El. 729.0) sigma'_0 = 1,850 psf, net stress increase under service loads Delta sigma = 900 psf "
    "(total final effective stress sigma'_f = 2,750 psf), and total unit weight gamma_t = 120 pcf.\n"
    "3. Analytical Basis: Review of immediate elastic settlement (Si) via the Schmertmann method (Calculation CB-GEO-007 Sheet 3) and "
    "evaluation of primary consolidation settlement (Sc) for the 18 ft clay layer under Terzaghi 1D consolidation theory, reconciled "
    "against geotechnical investigation warnings and field settlement monitoring data (Round 15, 06/26/2026)."
)

doc.paragraphs[17].text = (
    "1. Subsurface Profile and Stratum 2 Parameters (Reference: KGI-2024-0417 Rev.2 §4.3 & §8.1; Vantree Report VMT-2025-0109-CON; Geotech_Index_Test_Data.xlsx). "
    "Block C spread footings are founded on Stratum 1 sand (~2.5 ft above the compressible Stratum 2 CL clay layer extending from El. 738.0 to El. 720.0, "
    "thickness H = 18 ft). Stratum 2 is a normally-consolidated, medium-plasticity lean clay (w_n = 32.9% - 33.4%, LL = 40-41, PI = 20-21). "
    "Established design parameters: Cc = 0.28, Cr = 0.045, e0 = 0.92, sigma'_0 = 1,850 psf at mid-layer (El. 729.0), sigma'_p = 1,900 psf, and gamma_t = 120 pcf.\n\n"
    "2. Immediate Elastic Settlement Analysis (Reference: CB-GEO-007 Sheet 3; Design Basis Memorandum Rev.2). "
    "Calculation CB-GEO-007 evaluates immediate elastic settlement (Si) using the Schmertmann strain-influence method with sublayers to depth 2B. "
    "For the governing interior footing (F-C6, 10.5 x 10.5 ft, net bearing pressure q_net = 3,730 psf), computed immediate settlement "
    "is Si = 0.90 in, representing the maximum immediate settlement across all 12 Block C footings. Differential settlement between adjacent footings "
    "(F-C6 to F-C7, 26 ft spacing) is 0.08 in, corresponding to an angular distortion of 1/3,900. Both total immediate settlement (0.90 in <= 1.0 in) "
    "and differential settlement (0.2 in diagonal max <= 0.5 in) satisfy project serviceability criteria on an immediate elastic basis.\n\n"
    "3. Omission of Long-Term Consolidation Settlement in CB-GEO-007 versus Geotechnical Warning (Reference: CB-GEO-007 Sheet 4; Kelbrook GIR Rev.2 §8.1 & §9.1). "
    "A critical discrepancy exists in the project record. Kelbrook GIR Rev.2 (§8.1 & §9.1) explicitly warned that the normally-consolidated 18 ft clay layer "
    "would undergo significant virgin primary consolidation settlement under sustained building loads, providing illustrative sensitivity values in Table 8-1 "
    "(ranging from 2.1 in to 5.9 in for stress increases between 300 and 1,000 psf) and mandating that the Structural Engineer of Record explicitly compute "
    "consolidation settlement. However, Calloway Braddock Calculation CB-GEO-007 (Sheet 4) omitted primary consolidation settlement entirely, stating "
    "\"Not computed. Serviceability taken from the immediate settlement result on Sheet 3.\" Independent geotechnical review indicates that primary consolidation "
    "settlement under Delta sigma = 900 psf is approximately 5.1 inches, which vastly exceeds the 1.0 in project total settlement tolerance.\n\n"
    "4. Field Settlement Monitoring Correlation (Reference: Settlement_Monitoring_BlockC.xlsx Sheets Readings & Trend Chart; Progress Meeting Minutes No. 26). "
    "As of the latest reading on 06/26/2026 (Round 15), cumulative settlement across Block C monitoring points (MP-1 through MP-12) ranges from "
    "-0.31 in (MP-12) to -0.61 in (MP-7, heaviest tributary load). The observed settlement of 0.61 in aligns well with immediate elastic settlement plus "
    "early consolidation. However, monitoring shows that the settlement rate has not stabilized (incremental settlement between 06/12 and 06/26 was 0.07 in "
    "at MP-7), and this reading was recorded prior to superstructure completion and full live load application. This confirms that total settlement "
    "will exceed the 1.0 in project tolerance unless properly evaluated and mitigated."
)

doc.paragraphs[20].text = (
    "• Determination: Although immediate elastic settlement (0.90 in max) meets criteria in Calculation CB-GEO-007, long-term primary consolidation "
    "settlement of the compressible clay aquitard was omitted from the structural calculations in direct contradiction of Kelbrook GIR Rev.2 guidelines. "
    "Furthermore, field monitoring (0.61 in cumulative as of 06/26/2026 with active, un-stabilized rates prior to full dead and live loading) indicates "
    "that total settlement will exceed the 1.0 in project tolerance.\n\n"
    "• Recommended Disposition: **Open** (Item 051 cannot be closed).\n\n"
    "• Action Required / What Must Be Produced: Calloway Braddock Structural Engineers, LLC (Structural Engineer of Record, Gregory Nash, PE) must produce "
    "a formal calculation addendum updating Calculation CB-GEO-007 to explicitly compute primary consolidation settlement of the 18 ft Stratum 2 CL clay layer "
    "(using Cc = 0.28, e0 = 0.92, sigma'_p = 1,900 psf, Delta sigma = 900 psf) and reconcile it against field settlement monitoring data (0.61 in cumulative "
    "at 06/26/2026) and project tolerances before Item 051 can be closed."
)

doc.paragraphs[23].text = "Rahul Nimkar"
doc.paragraphs[24].text = "Geotechnical Reviewer"
doc.paragraphs[25].text = "Thelbridge Project Management Services — Owner's Representative"
doc.paragraphs[26].text = "07/20/2026"

doc.save('Thelbridge_Verification_Memo_Item051_BlockC.docx')
print('Successfully updated and generated Thelbridge_Verification_Memo_Item051_BlockC.docx')
