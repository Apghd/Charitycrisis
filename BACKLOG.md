# Backlog

Changes we might make, and what we decided about them. Finished work is in the commit history; scoring changes are in [`docs/config_changelog.md`](docs/config_changelog.md).

## Open

Most important first.

| ID | Change | Type | Status | Why / notes |
|---|---|---|---|---|
| B1 | Put a `robots.txt` at the root of the domain | Site | Idea | Ours is ignored because crawlers only read the one at the root. Needs an `apghd.github.io` repository or a custom domain (see [README](README.md#dashboard-pages)). The `noindex` tag already keeps pages out of search, so this is a second safeguard. |
| B2 | Add Companies House liquidation data to the back-test | Scoring | Idea | "Failure" currently means removal from the register, not insolvency ([validation limits](docs/stage3_validation.md#limits-of-this-validation)). Only covers charities that are also companies. |
| B3 | Back-test the trustee factor and the Insolvent category | Scoring | Idea | Neither has been tested. Needs at least 12 months of outcomes after our first snapshot (29 Nov 2026), so not before Nov 2027. |

## Closed

Newest first. Keep rejected ideas here with the reason, so they aren't raised again from scratch.

| ID | Change | Outcome | Date | Reason / notes |
|---|---|---|---|---|

## How to use this file

- **Add:** put a new row in Open with the next unused ID. Never reuse an ID.
- **Type:** Feature, Bug, Scoring, Data, Site or Docs.
- **Status:** Idea → Agreed → In progress (name).
- **Close:** move the row to Closed as Done or Rejected, in the same commit as the change. Start the commit message with the ID (e.g. `B2: add Companies House outcomes`) so the two can be matched later.
- **Scoring changes** also follow [Changing the scoring](README.md#changing-the-scoring) in the README.
- **This repository is public.** Don't name clients, individual charities or people's private details here.
