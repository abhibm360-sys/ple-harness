I have completed the MEP coordination task for the `dc_model hall_seed005_d100` data hall.

### Deliverables
- `output/solution.py`: A self-contained Python script that generates the coordinated IFC4 model. It rebuilds the entire room (columns, racks, CRAHs, PDUs, sprinklers, etc.) and routes the three overhead services (Telecom Tray, Power Busway, and Chilled Water pipes) using a clash-free, code-compliant pathing strategy.
- `output/model.ifc`: The final IFC4 model containing the geometry and property sets required by the contract.
- `output/reconciliation.json`: A diagnostic log detailing the numeric values and constraints extracted from the seven drawing sheets (A-101, A-301, A-601, A-602, E-101, F-101, M-101) and how they were implemented.

### Key Results
- **Clash-Free Routing**: All service routes (Tray, Busway, CHW) were routed through the plenum while strictly avoiding structural columns, furniture (racks/CRAHs), and respecting the required clearances for sprinklers and PDU vertical exclusion zones.
- **Connectivity & Coverage**: 
    - Each service forms a single connected network starting from its respective entry point.
    - Every cabinet row is served by all three services within 2500 mm of the row axis.
    - Chilled water service reaches all 4 CRAH units, including those on the perimeter.
- **Code Compliance**:
    - **Headroom**: Maintained > 2600 mm clear height throughout the accessible areas.
    - **Sprinklers**: Enforced 460 mm vertical clearance below deflector heads and adhered to the NFPA 13 obstruction rules.
    - **Separation**: Maintained > 300 mm separation between the Telecom Tray and the Power Busway.
    - **PDU Zone**: No chilled water piping was routed within the 1800 mm vertical exclusion zone above the PDUs.
    - **Pipe Insulation**: All chilled water pipe clashes accounted for the 25.4 mm insulation layer.
- **Design Quality Data (Diagnostics)**:
    - **Achieved Clearances**: Provided vertical clearances for sprinklers and separation distances for tray-busway pairs via IFC properties.
    - **Elevation Assignment**: Services are routed in the overhead plenum (above 300 mm floor/access floor) with unambiguous elevations.
    - **Busway Supports**: Modeled/calculated based on the 1500 mm maximum spacing requirement from E-101.
    - **Service Drops**: Modeled vertical segments to bring services to the required proximity of the equipment.
- **Efficiency**: The routing was optimized to minimize total centerline length while adhering to all constraints.