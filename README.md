# IJVSS reference checker

Local Python prototype for reviewing Word manuscripts. Uses the standard library. Run from this directory with Python 3. Tested on Python 3.15.

| Command | Purpose |
|---|---|
| `python3 highlight.py` | Create numbered Word copies with comments in reviews/ |
| `python3 highlight.py --autofix` | Apply conservative punctuation fixes and annotate remaining findings |
| `python3 highlight.py --verify` | Check current copies without writing files |
| `python3 highlight.py --clean` | Strip checker annotations and validate the latest working copies |
| `python3 -m unittest` | Run the automated tests |

Supply a folder or DOCX path to limit the scope. Review files in needs_review/ before running cleanup. Autofix retains warnings for manual inspection. Cleanup allows warnings alone to pass into cleaned/. Verification exits with 2 for unresolved errors and 1 for processing failures.

The checker expects a standalone References heading and one entry per paragraph. It uses direct italics and provisional journal rules. Confirm editorial decisions before publication. Manuscripts and generated outputs are ignored by Git.

## History

Version control began after the first working prototype. Commits marked “Reconstructed” group the work by milestone using the available source and development record. Their timestamps reflect repository creation. Intermediate snapshots approximate the earlier implementations.

Run `git log --oneline --reverse` to see the milestones.
