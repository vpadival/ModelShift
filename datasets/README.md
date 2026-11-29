# Datasets

The [Northstar Desk policy](support_policy.md) defines the fictional support rules. [The benchmark](support_tasks.jsonl) contains 100 manually authored synthetic prompts, with 20 per category. Each JSON line holds the task ID, category, difficulty, prompt, and the expected intent, action, and escalation decision.

Each category has five policy cases with four variations each. The 50 easy, 25 medium, and 25 hard labels describe wording and rule boundaries by author judgment. The variations are deliberately similar and single-intent. Scores measure exact policy classification on this closed dataset. They do not measure multi-turn handling, real support resolution, safety, multilingual robustness, or tool execution. The dataset contains no customer data and should not be used to train either model under comparison.
