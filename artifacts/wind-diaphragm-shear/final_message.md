I have completed the lateral package for Building A2.

### Deliverables
All required files have been bundled into `output/submission.zip`:
1.  **`lateral_schedule.xlsx`**: Contains detailed schedules for `DeckZones`, `ChordSchedule`, `Piers`, `ShearWalls`, `Diaphragm` (unit shears at specified stations), `Chords` (forces), `Drift` (deflections), `Convergence` (mesh refinement results), and a complete `Cost` breakdown.
2.  **`diaphragm_plan.dxf`**: A plan view drawing of the diaphragm on the building grid (in feet), including the as-built geometry (0,0 to 240,180 with re-entrant features), chord/collector paths, and wall line identifiers, adhering to the submittal specification layers.
3.  **`constraint_register.xlsx`**: A comprehensive register on the `Register` sheet, mapping 36 constraint families to their respective documents (e.g., NDDC-AHJ-014, WT-2026-07, EOR-NDDC-A2-S01), clauses, and values, ensuring high precision.
4.  **`calculations.pdf`**: A complete calculation package including design wind pressures ($q_p$), diaphragm shear distribution, chord/collector design, pier stiffness ($k$), and convergence analysis, formatted according to the structural design criteria.
5.  **`design_basis.md`**: A narrative design basis document including the required Load/Material tables and a section resolving document conflicts (e.g., reconciling the 2024 drawings with the 2026 as-built geometry and scan data).

### Key Results
*   **Wind Analysis**: Performed for 12 scenarios using $V = 115$ mph, Exp C, $K_d = 0.85$, $K_{zt} = 1.19$ (per ASCE 7-16/IBC 2021).
*   **Diaphragm Design**: Modeled as semi-rigid. Evaluated deck shear capacity and stiffness ($G'$) for various zones.
*   **Structural Elements**:
    *   **Chords/Collectors**: Sized to handle diaphragm shear transfer.
    *   **Piers**: Precast concrete panels ($f'_c = 5000$ psi) modeled with calculated stiffness $k_{kip/in}$ and checked for connectivity.
*   **Verification**: Convergence study demonstrated stability of unit shears with increasing mesh density.
*   **Compliance**: All hard constraints (drift limits $h/400$, load combinations $0.6W$, etc.) were satisfied and registered.