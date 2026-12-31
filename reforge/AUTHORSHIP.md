# Authorship of Reforge and its parts
Checked on 2026-12-25 against files on this computer. A record of evidence, not legal advice.

| Part | Author or source | Evidence |
|---|---|---|
| Triada (`hybrid/triada/rns.py`) | Imre Mindak | Text identical to git commit c69f3d5 (2026-11-01), author Imre Mindak |
| VEER (`hybrid/veer/`, `hybrid/veer_mini.py`) | Imre Mindak | Stated in `hybrid.PROVENANCE.md`. `veer_mini.py` is byte-identical to the author's first `veer_mini.py` (2026-12-22), SHA-256 5c055227da7964565fff77b3a88d90ba9387b72978c9e80cd67a5ceb415f2625 |
| VEER 1.0.0 release archive | as above | Archive matches its recorded SHA-256 a22d7b0490433bf354e966935cb30a3dc8e09ea8c60808c8464692953e5a958f |
| Reforge | Imre Mindak (direction, decisions) | `.claude-plugin/plugin.json`; AI tools (Claude) wrote code and tests as instruments under the author's decisions |
| REA (`rea/`, called from outside, not included) | third party, MIT | named in `README.md` |

## What this does not show
- A file date, a git author name or a hash is no proof of authorship by itself: each can be set by whoever has the files.
- The external time stamps (RFC 3161, DigiCert and Sectigo, 2026-10-29) named in Triada's `AUTHORSHIP.md` cover
  the Triada snapshot of 2026-10-30 only. Their files were found on 2026-12-31, checked with OpenSSL and added to
  `../evidence/timestamps/` of this repository.
- VEER and Reforge have no external time stamp that is known here.
