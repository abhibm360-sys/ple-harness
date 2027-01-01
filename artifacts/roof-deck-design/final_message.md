I have completed the roof deck design for Building A of the DC-2 Helena data centre.

### Deliverables
The following files are included in `output/submission.zip`:
1.  **`deck_design.xlsx`**: A complete design including:
    *   **Zones**: Defined rectangles covering the 240' x 180' roof, specifying gage, support patterns (e.g., `36/12`), sidelap types, and sidelap counts.
    *   **DesignBasis**: All required parameters including snow loads (PG, Lr, drifts), wind loads (qh), seismic parameters (SDS, SD1, R, etc.), and diaphragm classification.
    *   **Drifts**: Detailed surcharge and bounding coordinates for MEP-PH-1, SCR-N, PARAPET, and RTU-1.
    *   **CalcSummary**: Governing scenarios (S01-S10) for each zone, with peak gravity, shear, and uplift demands and capacities.
    *   **Diaphragm**: Analysis results for lateral scenarios, including max shear, deflection, chord forces, and collector forces.
    *   **BOM**: A full Bill of Materials for deck area (by gage), fasteners, and sidelap connectors.
2.  **`roof_deck_plan.dxf`**: A technical drawing of the roof framing and deck zoning, using appropriate layers (`S-DECK-ZONE`, `S-DECK-TEXT`, `S-FRAMING`, `S-OPENING`) and project grid coordinates.
3.  **`constraint_register.xlsx`**: A register of all governing requirements from the project documents and standards (UFC, eCFR) used in the design.
4.  **`design_basis.md`**: A detailed engineering narrative explaining the design methodology, load combinations, diaphragm analysis, and zoning logic.

### Key Results
*   **Structural Integrity**: The design satisfies all gravity (strength and deflection), lateral (diaphragm shear, chord, and collector forces), and uplift requirements.
*   **Optimization**: The deck was zoned to minimize material use, utilizing higher gages only where required by snow drifts, wind uplift, or high diaphragm shear, while selecting the most cost-effective fastener patterns and sidelaps.
*   **Seismic & Wind**: The diaphragm was classified and analyzed according to the design criteria, ensuring proper load transfer to the eight braced frames.
*   **Compliance**: The design adheres to the specified wind and seismic loads, snow drift profiles, and attachment rules.