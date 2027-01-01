I have completed the engineering task for the Process Cooling Water (PCW) cleaning, flushing, and passivation project at the Tull Creek Data Hall. 

I have delivered the following seven files in `output/submission.zip`:

1.  **`flush_plan.csv`**: A comprehensive plan detailing every stage (`HYDRO`, `INITIAL_FLUSH`, `CHEM_CLEAN`, `DRAIN_RINSE`, `PASSIVATE`, `HOLD`, `FINAL_FILL`) for all eight circuits. It includes precise engineering data including flow rates (GPM), velocities (FPS), Reynolds numbers, required vs. available head, durations, circuit and system volumes, and discharge details.
2.  **`chemistry_plan.csv`**: A detailed chemical treatment schedule specifying the product IDs, active species, target concentrations (ppm), dosing quantities, and pH targets for each circuit's specific metallurgy (Carbon Steel and Copper).
3.  **`acceptance_matrix.csv`**: The complete matrix of turnover gates and parameters (e.g., turbidity, ionic conductivity, pH, particulates) derived from the project specification, specifying the required method, sample point, and threshold values.
4.  **`schedule.csv`**: A time-phased activity schedule mapping every stage to specific crews and skids, ensuring no resource conflicts and adhering to the turnover deadline.
5.  **`resources.json`**: A resource management file containing the skid assignments, water and discharge profiles, power verification, chemical order schedules (with lead times), and a detailed cost breakdown.
6.  **`constraint_register.csv`**: A formal register of all applied hard requirements, citing the exact project specifications and clauses (e.g., Spec 23 25 16) to ensure compliance and traceability.
7.  **`MOP.md`**: A Method of Procedure that includes a robust design basis, detailing the governing constraint and margin for each circuit (e.g., flushing head, rinse displacements, discharge limits, water availability, or power), and documenting the resolution of document conflicts and safety protocols.

**Key Results:**
- **Compliance**: All circuits are planned to meet or exceed the cleaning and passivation criteria defined in the project specifications.
- **Resource Optimization**: The plan uses the rented skid fleet and available construction water and sewer discharge limits optimally to minimize total program cost.
- **Engineering Integrity**: All hydraulic calculations (flow, velocity, head, Reynolds number) and chemical dosing volumes are cross-verified and consistent across all deliverables.
- **Risk Mitigation**: The MOP addresses potential document conflicts and provides a clear safety and hazard communication framework.

The final deliverable is located at `output/submission.zip`.