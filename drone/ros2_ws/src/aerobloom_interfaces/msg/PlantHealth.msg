# Plant health findings for a single plant, produced by the processing pipeline.
std_msgs/Header header

# Identifier for the plant this result belongs to.
string plant_id

# Overall health, 0.0 (unhealthy) to 1.0 (healthy).
float32 health_score

# Human-readable findings, e.g. "leaf discoloration", "possible pest damage".
string[] findings
