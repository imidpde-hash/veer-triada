# Third-party material

Everything not listed here is the work of the project under the [Apache License 2.0](LICENSE), see also [NOTICE](NOTICE) and [AUTHORSHIP](AUTHORSHIP.md).

## Included in this repository

| Material | Where | Licence |
|---|---|---|
| Occupancy Detection, Luis Candanedo, 2016, UCI, [doi:10.24432/C5X01N](https://doi.org/10.24432/C5X01N) | `stand/data/occupancy.zip` | CC BY 4.0, unchanged |
| Golos Text font | `veer/web`, `stand/ui`, `hybrid/assets` | SIL Open Font License, text next to the font |
| Tabler Icons | `veer/web` | MIT, text next to the files |
| html-to-image | `veer/web` | MIT, text next to the files |
| Linux programs `triada-cpp-linux-x86_64`, `veer-triada-linux-x86_64`, `hybrid.origin.bin` | `hybrid/bin`, `reforge/hybrid/bin`, `reforge/hybrid.origin.bin` | built from the sources here; contain parts of the Rust and GCC runtime libraries under their own licences |

## Needed for some checks, not included

Amaranth (BSD-2-Clause), Yosys and YoWASP (ISC), nextpnr (ISC), Verilator (LGPL-3.0 or Artistic-2.0), Rust (MIT or Apache-2.0), wasmtime (Apache-2.0 with LLVM exception) and the packages in `triada/app/requirements.lock.txt`. Details: [triada/ATTRIBUTION.md](triada/ATTRIBUTION.md).

REA (MIT) reads compiled files for Reforge. It is called from outside. The files `reforge/out/**/rea/*.json` are its output.

## Ideas that came before

- Williams, Kilburn, Tootill: Manchester Baby, 1948
- Barsi, Maestrini: error correction in residue number systems, [1973](https://openportal.isti.cnr.it/data/1973/488452/1973_488452.pdf#page=3)
- Maeda, Sakama: finding the rules of cellular automata, [paper](https://web.wakayama-u.ac.jp/~sakama/papers/jca07.pdf)
- The three moduli 2^n-1, 2^n, 2^n+1, for example [this article](https://link.springer.com/article/10.1186/s13634-023-01037-8)
- Miller 1976, Rabin 1980, Jaeschke 1993; Pollard 1975, Brent 1980

Trademarks belong to their owners. Lattice, iCE40 and ECP5 are named only to say which chip data the tools used.
