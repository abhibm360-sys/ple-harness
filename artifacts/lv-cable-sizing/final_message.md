I have completed the engineering task for the Building 4210, Consolidated Support Facility low-voltage wire schedule. I have performed the necessary calculations for conductor sizing, ampacity corrections, voltage drop, and duct bank thermal management based on the project documents provided in the data room.

### Deliverables
The complete package has been compiled into `output/submission.zip` and includes the following files:

1.  **`wire_schedule.csv`**: A comprehensive schedule of all 32 circuits, including conductor sizes (trade sizes), material (CU/AL), equipment grounding conductor (EGC) sizes, raceway and duct assignments, design and corrected ampacities, voltage drop calculations (individual and cumulative), and governing constraints.
2.  **`E-621_wire_schedule.dxf`**: A professional CAD drawing containing the project title block (Project #4210, Sheet E-621) and the wire schedule, perfectly synchronized with the CSV data.
3.  **`calc_book.xlsx`**: The engineering calculation book containing:
    *   `front_sheet`: All design parameters (ambient temperatures, soil resistivity, voltage drop limits, etc.) with their respective source documents and clauses.
    *   `duct_assignment`: The mapping of parallel conductor sets to specific duct identifiers.
    *   `cost_ledger`: A detailed breakdown of material and labor costs for conductors, terminations, and raceways, totaling the installed package cost.
4.  **`design_basis.md`**: The engineering narrative, beginning with a structured JSON block of all design assumptions and concluding with a detailed prose explanation of the codes of record (NFPA 70, IBC), environmental conditions, voltage drop budget allocation, and duct bank thermal considerations.
5.  **`constraint_register.xlsx`**: A code-compliance matrix tracing every design decision back to its governing document and clause, ensuring all hard and soft requirements were engineered to.

### Key Results
*   **Compliance**: All 32 circuits meet or exceed the ampacity, voltage drop, and thermal requirements mandated by the project criteria.
*   **Optimization**: The conductor package was minimized for cost while satisfying all constraints, including the complex mutual heating requirements in the underground duct banks.
*   **Traceability**: Every technical parameter and selection is fully traceable to the project data room, providing a clear audit trail for the Engineer of Record.