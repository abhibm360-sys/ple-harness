I have completed the engineering design and documentation for the three condenser water heat rejection plants (CUP, ANNEX, and LAB) at the Papago Federal Center.

### Deliverables:
- `output/submission.zip`: A comprehensive package containing the following for each plant:
    - `CT_SCHEDULE_P.dxf`: Cooling tower schedules and roof layouts with prescribed layers (`M-CTWR-SCHD`, `M-CTWR-PLAN`, `G-TBLK`), tag/key formatting, and plan coordinates.
    - `CT_CALC_P.xlsx`: A five-sheet calculation workbook (`DesignPoint`, `OffDesign`, `WaterBalance`, `Energy`, `LifeCycleCost`) populated with detailed annual simulation results (at least 40 scenario bins) and life-cycle cost analysis.
- `constraint_register.csv`: A full registry of all applicable requirements, citing the correct governing documents and clauses (e.g., DC-02, EC-01, PW-LTR-014, etc.) and mapping them to their respective plant or package bounds.
- `design_basis.md`: A formal design basis document detailing the governing documents, resolution of the three documented conflicts (Wet-bulb basis, Evaporation method, and the third identified in DC-02), the calculation methodology, and the governing constraints for each plant.

### Key Results:
- **Design Philosophy**: Each plant was designed to maximize life-cycle net savings according to 10 CFR Part 436 Subpart A, balancing higher first costs (larger cells, improved motors) against long-term energy and water savings.
- **Conflict Resolutions**:
    - **Conflict 1 (Wet-Bulb)**: Resolved by adopting the NCEI POR wet-bulb basis for performance simulation as per the engineering design criteria.
    - **Conflict 2 (Evaporation)**: Adopted the `LOSS-FACTOR` method for water balance calculations to ensure conservative makeup water estimates.
    - **Conflict 3**: Resolved as specified in DC-02 Section 9.1.
- **Compliance**:
    - **Water Allocation**: All plant designs remain within the reclaimed water allocations specified in `PW-LTR-014` and `PW-LTR-019`.
    - **Electrical Capacity**: Peak coincident demand for all plants was verified against the existing MCC spare capacities (E-601).
    - **Structural/Siting**: Tower footprints and operating weights comply with the roof framing plans (S-401) and clearance requirements.
    - **Water Chemistry**: Cycles of concentration (COC) were optimized to stay within the limits allowed by the water treatment program (`WT-01`) at design return temperatures.
- **Economic Performance**: All designs achieve positive net savings relative to the basic design, with LCC calculations performed using the latest NIST/federal economic data.