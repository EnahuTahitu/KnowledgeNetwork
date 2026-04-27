# Step 3: Building the Undirected Graph

## Objective
Transform the JSON data into a weighted adjacency network using `python-igraph`.

## Requirements
- **Library**: `python-igraph`.

## Logic
1. **Initialize**: Create an empty `igraph.Graph(directed=False)`.
2. **Node Creation**: Create a node for every unique standardized keyword. Store the total frequency of each keyword as a node attribute `size`.
3. **Edge Creation (Clique Expansion)**:
    - For every publication, take the list of keywords.
    - Create an edge between every possible pair of keywords in that list.
4. **Weighting**:
    - If an edge already exists, increment its `weight` attribute by 1.
    - This creates a strong bond between keywords that appear together often.
5. **Pruning**: (Optional) Remove nodes that appear only once in the entire corpus to reduce noise.

## Output
An internal `igraph` object ready for clustering.