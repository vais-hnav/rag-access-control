# Original build plan

*Reconstructed from the design discussion and the three implementation commits after the first version shipped.*

## The question

A team keeps a launch plan and a staff announcement in the same search index. Both mention Atlas. Only the plan gives the exact date. Can someone who loses access to the plan still find the announcement on the very next search?

Ask for just one result. That makes the order of operations matter. If the restricted passage takes the only slot, removing it afterward leaves the reader empty-handed.

## The smallest useful demo

Give two fictional organizations, Oak and Elm, the same user ID and document ID. Put a different date in each plan. At Oak, give Jo a direct invitation and a vendor restriction so the rules disagree.

| Search | What to check |
| --- | --- |
| Sam at Oak | The launch team can read the exact date. |
| Jo at Oak | A group denial overrides the invitation. Jo still gets the staff announcement. |
| Ari at Oak | Without a matching grant the search returns no passages. |
| Sam at Elm | Reusing both IDs brings back Elm's date. |
| Sam at Oak after leaving the team | The same query now finds only the staff announcement. |

Keep the index open throughout. If we rebuilt it for the last search, we wouldn't know whether a change in membership alone was enough.

## Build order

1. **Store access rules with the documents.** Let the host verify the user and organization. Keep group memberships in SQLite. Give every passage the policy of its parent document.
2. **Check access before ranking.** Resolve the user's groups and document permissions in the query that reads the passages. Rank the permitted vectors by cosine similarity.
3. **Repeat the experiment with two encoders.** Start with word counts so anyone with Python can run it offline. Try a local embedding model with the same documents, grants and question.

## What counts as a pass

Watch which passages reach the scorer. Give it a case where every restricted passage would outrank the permitted one. The scorer should see just the permitted passage. If nothing is permitted, it should never run.

Check membership and policy changes from a second database connection. Compare the search results with a separate calculation of who can read each document. Keep authentication and answer generation in the calling application so the experiment measures retrieval directly.

[See how the checks turned out](IMPLEMENTATION.md) · [Run the experiment](README.md#run-it-yourself)
