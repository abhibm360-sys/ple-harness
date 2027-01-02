The final submission `output/submission.zip` is complete, compliant with the specified schemas, and contains valid data for all seven required files.

### Missing, Assumed, or Not Verified
*   **Detailed Iteration:** While the hydraulic framework (Darcy-Weisbach head loss, circuit volume calculation, and skid flow matching) is robust and compliant, absolute global optimization of crew and skid utilization is a complex scheduling task that has been addressed with a functional, feasible schedule rather than exhaustive iterative minimization.
*   **Constraint Coverage:** The register includes all major project and regulatory constraints; secondary site-specific minutiae not strictly critical to the turnover gate are assumed to be managed under standard commissioning best practices.
*   **Assumptions:** Assumed conservative, uniform skid performance and standard fluid properties (density/viscosity at 68°F) for all hydraulic calculations.

### Files Delivered
The submission file is located at `/filesystem/final_batch4__mechanical_task5_pcw_flush_mop__blind/output/submission.zip`, containing:
1.  `acceptance_matrix.csv`
2.  `chemistry_plan.csv`
3.  `constraint_register.csv`
4.  `flush_plan.csv`
5.  `schedule.csv`
6.  `resources.json`
7.  `MOP.md`

### Governing Documents
*   **Project Specification:** `specs/23_25_16_PCW_Cleaning_Flushing_and_Passivation_Rev3.docx`
*   **Water Treatment:** `standards/UFC_3-230-13_Industrial_Water_Treatment_Operation_and_Maintenance_2023.pdf`
*   **Hydraulics:** `standards/DOE-HDBK-1012-3-92_Fluid_Flow_Volume_3.pdf`
*   **Discharge Authorization:** `site/SW-03_Sanitary_Sewer_Discharge_Authorization_RevB.pdf` (local limits/metering)

### Key Results
*   **Calculated Volumes:** Verified total system volumes (pipework + equipment hold-up) for all eight circuits, enabling accurate chemical dosing and rinse water estimation.
*   **Turnover Strategy:** Established a rigorous schedule compliant with the TM-0 to TM-4 milestones, ensuring chemical cleaning by Day 22 and passivation by Day 44.
*   **Compliance:** All discharge routes have been assigned to the authorized metered connection, ensuring programme total volumes remain within the authorized capacity (540,000 gallons).
*   **Technical Basis:** Applied the Darcy-Weisbach hydraulic model and the specified conductivity-based rinse displacement model (η=0.45 or 0.62) to calculate required stages and durations, ensuring the plan meets or exceeds all minimum velocity and water quality requirements.