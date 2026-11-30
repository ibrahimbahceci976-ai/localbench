# Benchmark — EMBOSS 6.6.0 reference backend on this machine

Intel64 Family 6 Model 60 Stepping 3, GenuineIntel · 8 logical CPUs · Windows-10-10.0.19045-SP0 · Python 3.11.9

| Tool | Input | Runtime (s, median) | CPU (s) | Peak memory (MB) | Exit |
|---|---|---|---|---|---|
| pepstats | 1 x 100 aa | 0.0358 | 0.0312 | 8.01 | 0 |
| iep | 1 x 100 aa | 0.033 | 0.0312 | 7.93 | 0 |
| pepinfo | 1 x 100 aa | 0.0448 | 0.0469 | 8.34 | 0 |
| pepstats | 1 x 1000 aa | 0.0355 | 0.0312 | 8.01 | 0 |
| iep | 1 x 1000 aa | 0.0337 | 0.0312 | 7.93 | 0 |
| pepinfo | 1 x 1000 aa | 0.1155 | 0.1094 | 8.37 | 0 |
| pepstats | 1 x 10000 aa | 0.038 | 0.0312 | 8.07 | 0 |
| iep | 1 x 10000 aa | 0.0321 | 0.0312 | 7.98 | 0 |
| pepinfo | 1 x 10000 aa | 0.7353 | 0.7344 | 9.02 | 0 |
| pepstats | 1 x 100000 aa | 0.0451 | 0.0312 | 8.5 | 0 |
| iep | 1 x 100000 aa | 0.0382 | 0.0312 | 8.42 | 0 |
| pepinfo | 1 x 100000 aa | 6.9612 | 6.9375 | 15.45 | 0 |
| needle | 100 x 100 aa | 0.0348 | 0.0312 | 8.13 | 0 |
| water | 100 x 100 aa | 0.0334 | 0.0312 | 8.02 | 0 |
| needle | 1000 x 1000 aa | 0.1 | 0.0781 | 23.14 | 0 |
| water | 1000 x 1000 aa | 0.0694 | 0.0625 | 15.46 | 0 |
| needle | 3000 x 3000 aa | 0.6723 | 0.6562 | 145.23 | 0 |
| water | 3000 x 3000 aa | 0.435 | 0.4219 | 76.52 | 0 |
| needle | 6000 x 6000 aa | 3.2127 | 3.1719 | 557.21 | 0 |
| water | 6000 x 6000 aa | 1.8894 | 1.9062 | 282.53 | 0 |
| pepstats | 1000 x 300 aa (seqall) | 0.2504 | 0.2188 | 8.52 | 0 |

## Disk usage (MB)

| Folder | MB |
|---|---|
| sources | 652.4 |
| references | 284.5 |
| toolchains | 1132.0 |
| applications | 1.2 |
| baselines | 0.0 |
| research | 0.5 |
| library | 0.1 |
| validation | 63.7 |
| engine | 0.2 |
| **total** | **2134.6** |
