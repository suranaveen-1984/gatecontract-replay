# Contributing

The project welcomes reproducible examples and technically grounded critique when opened for contributions. During private release preparation, do not distribute repository contents or invite external collaborators without approval.

## Propose a change

1. Describe the release-gate decision problem, the current behavior, and what outcome you expect. Compare with existing approaches where relevant.
2. Supply a minimal synthetic fixture, expected labels and environment/version details. Do not include company-specific configuration, customer data, secrets, real incident logs or endpoints.
3. For code changes, add a focused test and run `python -m unittest discover -s tests -v` and `python ci_check.py`. If changing a checked-in expected report, explain each meaningful delta first.
4. Separate observed results from hypotheses. Identify the actual contribution, review and relevant sources; preserve required third-party licenses and notices. Submit contributions under the repository's Apache-2.0 license only if authorized to do so.
5. Be respectful in reviews. Critique design decisions rather than people; avoid unsolicited promotion or unsupported performance claims.

Do not introduce automated traffic changes or live credentials into the replay engine. Integration work must run on an explicitly isolated disposable environment.
