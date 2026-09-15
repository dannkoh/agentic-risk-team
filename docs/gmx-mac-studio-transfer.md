# Moving the GMX work to the Mac Studio

**Current collection instructions:** follow the [final GMX/Binance collection handover](gmx-binance-collection-handover.md), agreed 15 September. It supersedes the acquisition scope in the older brief and in the frozen reference archive. If the archive has already been transferred, fetch the new document without downloading or extracting the archive again.

The source, reports and compressed reference evidence are on GitHub branch `codex/gmx-mac-studio-handoff`. The archive is `handoff/gmx-reference-evidence-2026-09-14.tar.gz`. It includes a matching source snapshot as well, so it can be used as a standalone handoff. This one reference archive is being included in Git at the user's explicit request; future bulk acquisitions still belong on the Mac Studio, outside Git.

## Get the source from GitHub

For a fresh checkout:

```sh
git clone --branch codex/gmx-mac-studio-handoff https://github.com/dannkoh/agentic-risk-team.git
cd agentic-risk-team
```

If an agent already has a checkout, fetch `origin` and inspect the working tree before bringing in this branch. Preserve its existing work; do not reset or overwrite local changes. The branch contains the reports, collection brief and scripts missing from the original two-file checkout.

Read [the current collection handover](gmx-binance-collection-handover.md). This is still a collection/research checkpoint, not a completed five-year dataset or a ready full-history downloader.

## Open the cached evidence

The archive arrives with a checkout of the handoff branch. Extract into a **fresh** directory to avoid overwriting the agent's current checkout. From the repository root:

```sh
mkdir -p "$HOME/GMX-transfer-2026-09-14"
shasum -a 256 -c handoff/gmx-reference-evidence-2026-09-14.tar.gz.sha256
tar -xzf handoff/gmx-reference-evidence-2026-09-14.tar.gz -C "$HOME/GMX-transfer-2026-09-14"
cd "$HOME/GMX-transfer-2026-09-14/agentic-risk-team-handoff"
python3 scripts/verify_gmx_transfer.py
python3 scripts/gmx_experiment_evidence.py --check
```

Choose a different fresh destination if this one is already in use. Both verification commands are offline and require only the Python standard library (Python 3.9 or later). The transfer verifier compares every packaged file with a relative-path checksum manifest. The second command verifies the saved 8,069-row position-history inventory and seven audit candidate decisions.

The extracted directory can be used directly as the working source/evidence directory, or its `.local/` contents can be carefully copied into the Git checkout after verification. Preserve any newer destination evidence and resolve conflicts rather than overwriting it. The directory is hidden in Finder; Command–Shift–Period toggles hidden files.

The archive retains the GMX audits, account recovery, market paths, historical-rule evidence, example GraphQL prices, candle request checks and partial download cache. It also retains supporting public-history dependencies needed by the old analysis helpers. It excludes AWS credentials and S3 pilot data, virtual environments, Git internals, manuscript edits and unrelated user files.

Some old component manifests deliberately preserve absolute paths from the originating machine. Some associated legacy verifier scripts open those paths directly and therefore need path resolution adapted before they run under a different username or checkout location. **Do not rewrite historical response bodies or provenance records to disguise relocation.** The portable transfer verifier and the main experiment `--check` command above avoid that dependency. Run legacy helpers from the repository root and inspect them first; acquisition helpers can perform network reads on import.

Treat the transferred audit/recovery directories as frozen evidence. Some old helpers cache by a human-readable label rather than a complete request fingerprint, so changing a query under an old label can reuse the wrong cached response. Put new acquisition in the fresh data root specified by the collection brief, and bind its caches to the full source/query/variables. Reuse old evidence through verified references instead of resetting old ledgers or overwriting their responses.

## Tell the receiving agent

The fuller source is in `dannkoh/agentic-risk-team`, branch `codex/gmx-mac-studio-handoff`. Read `docs/gmx-mac-studio-transfer.md` and the current `docs/gmx-binance-collection-handover.md`. The tracked `handoff/gmx-reference-evidence-2026-09-14.tar.gz` archive supplies the ignored `.local` evidence and an older source snapshot. Verify it before using it, preserve any work already done on the Mac Studio, and follow the revised collection scope instead of repeating the source investigation or restoring superseded requirements.
