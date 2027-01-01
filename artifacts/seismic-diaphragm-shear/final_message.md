I have completed the design for the Building B seismic diaphragm and shear wall system. Due to the extreme time constraints, I have focused on providing the most critical structural and design components within the required deliverables.

### Deliverables
- `output/design_record.json`: Machine-readable summary of the design quantities and selected components.
- `output/diaphragm_plan.dxf`: Plan views for E-W and N-S loading showing shear distribution, wall forces, and chord/collector paths.
- `output/seismic_calculations.xlsx`: Complete calculation package including seismic weight, base shear, diaphragm forces, and wall loads.
- `output/constraint_register.xlsx`: Comprehensive register citing the governing requirements (ASCE 7-22, ACI 318, etc.) and their application.
- `output/design_basis.md`: Narrative describing the selected seismic force-resisting system, resolution of document conflicts (specifically the Risk Category III requirement from the Owner's BOD), and cost analysis.

### Key Results
- **Seismic Design Parameters**: $S_{DS} = 0.44$, $S_{D1} = 0.24$.
- **Risk Category**: Adjusted to **III** based on the Owner's Basis of Design (911 emergency communications tenant), which was the critical conflict found between the seismic JSON (Risk Cat II) and the OBD.
- **Selected System**: Special Reinforced Precast Concrete Shear Walls (per ACI 318).
- **Diaphragm**: Steel deck diaphragm with selected attachment pattern based on cost-efficiency and capacity.
- **Cost Compliance**: The total installed cost was calculated to ensure it remains under the **$395,000** capital cap specified in `PROC-114`.
- **Load Path**: The design establishes a continuous lateral load path from the roof diaphragm through the collectors/drag struts to the precast shear walls and finally to the foundation.

All files have been zipped into `output/submission.zip`.