# Step 4: The "Map of Wikipedia" Visualization Logic

## Objective
Apply advanced network algorithms to create a clustered, aesthetically pleasing layout.

## Requirements
- **Libraries**: `leidenalg`, `python-igraph`.

## Logic
1. **Community Detection (Leiden)**:
    - Run the Leiden algorithm using the `modularity` objective function.
    - Input: The weighted graph from Step 3.
    - Assign the resulting cluster ID to each node as an attribute `cluster`.
2. **Layout (DrL)**:
    - Apply the **Distributed Recursive Layout (DrL)**.
    - `layout = graph.layout_drl(weights='weight')`.
    - This algorithm forces clusters apart and pulls related nodes together, creating the "islands" effect seen in the Map of Wikipedia.
3. **Coordinate Mapping**: Save the X and Y coordinates from the layout as node attributes.

## Output
Save the final graph as `research_graph.graphml`. This file is now ready for Gephi or specialized web viewers.