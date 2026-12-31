# Time stamps of the first Triada version

`HASHES.sha256` holds the checksums of five files of the snapshot of 2026-10-30. DigiCert and Sectigo stamped the checksum of this list on **2026-10-29 at 23:45:36 GMT**.

```bash
openssl ts -verify -data HASHES.sha256 -in digicert.tsr -CApath /etc/ssl/certs
openssl ts -verify -data HASHES.sha256 -in sectigo.tsr -CApath /etc/ssl/certs
sha256sum MANIFEST.sha256        # must be the fourth line of HASHES.sha256
```

`MANIFEST.sha256` lists the 32 files of the first commit `b00e73c`. `python tools/check_repo.py` compares the files in `triada/` with it.

The archive, the git bundle and the author's note are not published here. The note is private, and the old history contains private paths. The author keeps the originals.

The stamps show that the files existed at that time. They do not show who wrote them. Whether they are qualified stamps under eIDAS has not been checked.
