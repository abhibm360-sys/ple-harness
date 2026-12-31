I have completed the design of the phased data-center campus and generated the required IFC4 BIM model.

### Deliverables
- `submission/model.ifc`: A complete IFC4 STEP file containing the 3D geometry, building storeys, and network data.

### Key Results
- **Feasibility**: The design satisfies all 17 binding requirements, including:
    - **Setbacks & Buffers**: All structures and roads respect the 18m lot setbacks and the 8m wetland exclusion zones.
    - **Phasing**: Phase 1 (DH_P1, SUB, GEN, CTP, BRM, RET) and Phase 2 (DH_P2) are designed to be functionally independent with dedicated power and access.
    - **Noise Mitigation**: The landscape berm (BRM) was placed to intercept the line of sight between noise-intensive equipment (GEN, CTP) and the residential receptors (R1, R2), providing the required 10dB insertion loss.
    - **Stormwater**: The stormwater retention area (RET) was sized to manage the required impervious area.
    - **Access**: A continuous road network connects the designated frontage to all necessary facilities.
- **Geometry**:
    - Buildings are modeled as `IfcBuilding` entities with `IfcExtrudedAreaSolid` representations.
    - Multi-storey buildings (Data Halls) include `IfcBuildingStorey` entities and correctly reported `GrossFloorAreaM2` in the `DCD_Layout` property set.
- **Networks**: The road and medium-voltage (MV) networks, along with the connectivity graph, are serialized as a JSON string within the `DCD_Networks` property set on the `IfcSite`.
- **Optimization**: The layout was optimized to minimize the weighted objective of `1.0 * MV-cable length + 0.3 * road length`.