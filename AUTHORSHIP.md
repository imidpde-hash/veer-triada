# Authorship

**Imre Mindak** is the originator of the idea and the leader of the projects Triada, VEER, VEER × Triada and Reforge: he set the questions, made the decisions, chose what to test and accepted or refused every phase.

AI tools (mainly Claude, in part others) wrote most of the code, tests and texts as instruments under his direction. The concept of VEER was worked out in dialogue with an AI at his request. This is stated openly because it is true and because it affects what the law protects.

The licence is Apache 2.0. Its section 4 requires that the [NOTICE](NOTICE) file stays with every redistributed copy. It contains this line:

> First developer and author of the idea: Imre Mindak

## Record

| Date | Event | Evidence |
|---|---|---|
| 2026-10-29 | Idea of Triada written down | hash of the note in [HASHES.sha256](evidence/timestamps/HASHES.sha256) |
| 2026-10-29 23:45:36 GMT | External time stamps for the first Triada version, 32 files | [DigiCert](evidence/timestamps/digicert.tsr), [Sectigo](evidence/timestamps/sectigo.tsr) (RFC 3161) |
| 2026-10-30 | First commit `b00e73c`, author Imre Mindak; phase 0 and phase 1 accepted | [evidence ledger](triada/artifacts/evidence-ledger.md) |
| 2026-11-27 | Memory test on two real PCs, bank circuit, routing | [lanes](triada/lanes) |
| 2026-12-22 | VEER 1.0, 1.1 and stand 1.5; replay on three PCs | [veer](veer), [stand](stand) |
| 2026-12-23 | Rust, Python and C++ hybrid; Reforge and its first two clean-room runs | [hybrid](hybrid), [reforge](reforge) |
| 2026-12-24 | SemmiCore Reforge 2.4 | [studio](studio) |
| 2026-12-28 | Reforge hardened, 47 of 47 tests | [decision log](reforge/.10x/decisions/engineering-manager/veer-first.md) |
| 2026-12-31 | All parts collected here and checked again | [verification](evidence/verification-2026-12-31) |
| 2027-01-01 | First publication, Apache License 2.0, decided by the author | [LICENSE](LICENSE) |

## What the time stamps prove

Both stamps were verified again on 2026-12-31 with OpenSSL (`Verification: OK`). They show that the listed files existed at that moment. Fourteen files of `triada/app` in this repository still have exactly the stamped checksum, among them all arithmetic modules. `rns.py`, the module that guards VEER and Reforge, is one of them: the same bytes are used in `stand/triada`, `hybrid/triada` and `reforge/hybrid/triada`.

Check it yourself: [evidence/timestamps](evidence/timestamps).

They do **not** prove who the author is, and they cover Triada only. VEER and Reforge have dated files and checksums, but no external stamp yet.

---

# Авторство

**Имре Миндак** является автором идеи и руководителем проектов «Триада», «ВЕЕР», «ВЕЕР × Триада» и Reforge: он ставил вопросы, принимал решения, выбирал, что проверять, и принимал или отклонял каждую фазу.

ИИ-инструменты (в основном Claude, частично другие) написали большую часть кода, тестов и текстов как инструменты под его руководством. Концепция ВЕЕРа выработана в диалоге с ИИ по его запросу. Это сказано открыто, потому что так и было и потому что это влияет на то, что охраняет закон.

Лицензия: Apache 2.0. Её раздел 4 требует, чтобы файл [NOTICE](NOTICE) оставался с каждой распространяемой копией. В нём есть эта строка:

> Первый разработчик и автор идеи: Имре Миндак

Метки времени DigiCert и Sectigo от 29.10.2026 23:45:36 GMT подтверждают, что файлы первой версии Триады существовали в этот момент. Четырнадцать файлов в этом репозитории до сих пор совпадают с заверенными байт в байт, в том числе весь арифметический код. Метки не доказывают, кто автор, и относятся только к Триаде. У ВЕЕРа и Reforge есть датированные файлы и контрольные суммы, но внешней метки пока нет.
