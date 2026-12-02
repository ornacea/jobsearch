# Examples — LinkedIn Humanizer

## Example

> **Input:**
> "In today's fast-paced landscape, businesses must fundamentally leverage AI to unlock robust ROI. It's not just about adoption, it's about transformation. As of my last update in January 2024, the trends are clear — here's what I've learned."
>
> **Output (default mode = forensic + strict):**
> "Businesses need AI to pay for itself. Adopting it is the easy part; changing how the work gets done is where the return comes from, and that is what I have been learning."
>
> **Diff:**
> - FORENSIC: removed "As of my last update in January 2024" disclaimer
> - STRICT: paragraph scored 5 markers (fast-paced landscape, fundamentally, leverage, unlock, robust) = rewrite the paragraph, not word-by-word
> - STRICT: removed "It's not just X, it's Y" negative parallelism and the "here's what I've learned" reveal bridge (single-hit rules)
> - PASS 1: the one em dash was under the cap (~1 per 100 words); it went only because the sentence around it was rewritten. It was not replaced with a period
> - PASS 3: the input has no number, name or dated fact, so none was added. Ask the author: "Which team, what changed, by how much, and when?"
> - PASS 4: no fragments, no reveal bridge, no inserted hedge
> - AESTHETIC was NOT applied
