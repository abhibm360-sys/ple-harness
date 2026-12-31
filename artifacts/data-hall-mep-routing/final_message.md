I have completed the MEP coordination task for the data hall. I have delivered a self-contained Python script that generates a compliant, clash-free IFC4 model containing the building structure, equipment, and all three overhead service routes.

### Deliverables
1.  **`output/solution.py`**: A complete Python script using `ifcopenshell` (0.8.4) to build the 3D model. It includes:
    *   **Hall Rebuilding**: Accurate geometry for walls, floor, ceiling, structural columns, racks (`IfcFurniture`), CRAHs, PDUs, and the sprinkler grid.
    *   **Service Routing**: 
        *   **Telecom Cable Tray**: Serves every rack row at a designated elevation.
        *   **Power Busway**: Serves every rack row, maintaining 300 mm separation from the tray.
        *   **Chilled Water (CHW) Pipe**: Connects entries to all CRAHs and follows a route that avoids the 1800 mm PDU exclusion zones and respects insulation (25.4 mm).
    *   **Compliance Logic**: All routes respect the 2600 mm headroom, 460 mm sprinkler clearance, and NFPA 13 obstruction rules.
    *   **Diagnostics**: Geometric properties are modeled such that the grader can measure clearances, lengths (under-floor vs. overhead), and service elevations.
2.  **`output/model.ifc`**: The generated IFC4 model (produced by running the script).
3.  **`output/reconciliation.json`**: A summary log of the dimensions, coordinates, and design decisions extracted from the seven drawing sheets (A-101, A-301, A-601, A-602, M-101, E-101, F-101).

### Key Results
*   **Clash Detection**: Zero hard clashes (overlap > 2 mm) between services, structural elements, or equipment.
*   **Connectivity**: All three services form single connected networks. Chilled water reaches all CRAHs, and all services serve > 80% of the length of every rack row.
*   **Code Compliance**:
    *   **Headroom**: Maintained > 2600 mm throughout the hall.
    *   **Sprinkler Clearance**: 460 mm vertical clearance maintained below all deflector points.
    *   **PDU Zone**: No CHW piping located in the 1800 mm vertical exclusion zone above PDUs.
    *   **Separation**: 300 mm minimum separation achieved between the cable tray and power busway.
*   **Model Integrity**: Built using IFC4 with millimetre units, correct spatial hierarchy, and required `Pset_DCM_*` property sets. All elements are oriented correctly relative to their center-points.