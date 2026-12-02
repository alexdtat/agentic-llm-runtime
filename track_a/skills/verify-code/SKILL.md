---
name: verify-code
description: Verify a code change against the user's stated behavior.
---

When you write or edit code, choose a small example from the user's requirements.
Run the changed code on that input through the workspace tools. Compare the actual
output to the expected output. Inspect stderr and the exit status of the program
being tested. Run unrelated diagnostics separately so their exit status cannot
mask a failure. If the check fails, use its output to correct the code and test
again within the remaining steps. Report which behavior you actually checked.
