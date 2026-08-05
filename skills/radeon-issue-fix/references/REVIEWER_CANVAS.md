# Cursor Canvas rendering contract

Input: the absolute path recorded in `state.json.canvas_request.source`. It must
be a valid `review-report.v1` JSON object. The Canvas is presentation only; never
rewrite that JSON from the Canvas.

Create one managed `.canvas.tsx` file in the current Cursor project's
`canvases/` directory. Import only from `cursor/canvas`, embed the report data
inline, and provide:

1. Header with generation time, active GPU/ROCm target scope, scope-skipped
   count, and complete/partial collection status.
2. Summary stats: total, accepted/deferred/dropped, classification and
   difficulty counts.
3. Repository completeness section with discovered, scope-skipped, collected,
   reviewed, and collection/enrichment errors.
4. Main Issue table containing:
   - repo and clickable Issue reference
   - title
   - AMD/ROCm relevance
   - bug / feature_gap / feature_new / other
   - classification confidence and deterministic/LLM source
   - difficulty
   - value, risk and priority
   - accepted/deferred/dropped
   - evidence and LLM grounding status
5. A short note that Reviewer scope reduces discovery but does not prove local
   executability; authoritative local GPU eligibility appears in End-to-End.

Use host theme tokens, no gradients, no shadows, no emoji and no hardcoded
colors. If the report is partial, surface that before the table rather than
hiding failed repositories. Link the final Canvas using its full absolute path.

On OpenCode or Claude Code, do not attempt to create a Cursor Canvas. Present
the generated `review-report.md` instead.
