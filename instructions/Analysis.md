# Step 5: Centrality Analysis and Gap Identification

## Objective
Extract scientific insights from the network structure.

## Analysis Metrics
1. **Influential Topics**: Rank nodes by **Betweenness Centrality** (topics that act as bridges between different research fields) and **Degree Centrality** (the most popular keywords).
2. **Thematic Pillars**: Summarize the Leiden clusters. For each cluster, list the top 5 most frequent keywords to "label" the research area.
3. **Rare/Niche Areas**: Identify "Leaf Nodes" (degree = 1) which represent highly specialized or emerging research.
4. **Knowledge Gaps**: Use the DrL layout to find "white space" between major clusters where no edges exist—these represent potential areas for interdisciplinary expansion.

## Final Deliverable
Generate `report.md` containing:
- Top 10 Central Topics.
- Description of the 5 largest Research Pillars (Clusters).
- List of "Isolated" or "Niche" research topics.