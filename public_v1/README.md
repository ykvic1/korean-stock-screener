# Public V1 preview (#1238)

This directory is deliberately outside docs/ (the existing Pages deployment). No production data is committed and no deployment is enabled. Serve a separate approved staging directory containing only index.html and ranks.json. The front end has no reference to private URLs, tokens, or raw data. noindex is not access control.

## Preview
Use synthetic fixtures only until data rights and access controls are approved. Run python -m unittest discover -s tests -p test_public_v1_export.py.

After explicit approval, run the exporter against one pinned read-only checkout of the existing personal snapshot:
python public_v1_export.py --docs /path/to/pinned/docs --asof YYYY-MM-DD --approval /private/rights.json --out /private/staging/ranks.json
The rights record must contain approved=true, a nonempty reference, and a fields list (required code,name,market,rank,score; optional areas,history). Keep it outside repository. This is a technical gate, not proof of a license.

## Future deployment integration (not activated)
Use a trusted successful personal verification completion event, not cron alone. Pin the validated commit and expected prior KRX session; verify JSON/CSV and rank history and actual private publication again. Do not assume a green workflow means data is current; skipped/recovery runs are possible. Publish only the two allowlisted files to a separately authorized destination with one writer, latest verified revision check immediately before atomic deployment, deduplication, and external HTTP verification. Never expose raw assets, approval record, logs or private artifacts. Same-day afternoon corrections need the latest verified revision rather than timestamp alone. An earlier delayed run must never overwrite a later accepted revision. Failure retains last good page with date and stale indicator. Do not add new cron or change existing collector, schedule, weights or Pages. Actual destination, rights, event wiring, access control, revision gate and deployment verification remain release gates.
