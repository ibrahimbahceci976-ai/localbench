# pepstats/iep bağımsız çapraz kontrol

Biopython: 1.88 · pI toleransı (model): ±0.001 · MW bağıl tolerans (Biopython): 0.0001

| Araç/vaka | Dizi | Golden pI | Model pI | Golden Charge | Model Charge | Golden MW | ProtParam MW | Golden A280 (red/cys) | ProtParam A280 | ProtParam pI (Δ) |
|---|---|---|---|---|---|---|---|---|---|---|
| pepstats/ubiquitin_default | UBIQ_HUMAN | 7.0114 | 7.0115 ✓ | 0.5 | 0.5 ✓ | 8564.84 | 8564.74 ✓ | 1490/1490 | 1490/1490 ✓ | 6.5616 (-0.450) |
| pepstats/lysozyme_default | LYSC_HUMAN | 9.3229 | 9.3229 ✓ | 9.5 | 9.5 ✓ | 16537.02 | 16536.85 ✓ | 36440/36940 | 36440/36940 ✓ | 9.3804 (+0.057) |
| pepstats/lysozyme_chicken_mono | LYSC_CHICK | 9.2076 | 9.2077 ✓ | 9.5 | 9.5 ✓ | 16228.02 | 16228.02 ✓ | 37470/37970 | 37470/37970 ✓ | 9.3646 (+0.157) |
| pepstats/dipeptide | DIPEPTIDE | 5.55 | 5.55 ✓ | 0.0 | 0.0 ✓ | 132.12 | 132.12 ✓ | 0/0 | 0/0 ✓ | 5.5250 (-0.025) |
| pepstats/multi_notermini | RAND1 | 4.6857 | 4.6858 ✓ | -4.5 | -4.5 ✓ | 14539.43 | 14539.28 ✓ | 50420/50545 | 50420/50545 ✓ | 4.9444 (termini yok, kıyaslanmaz) |
| pepstats/multi_notermini | RAND2 | 6.6817 | 6.6818 ✓ | 1.5 | 1.5 ✓ | 34559.39 | 34559.09 ✓ | 67380/68255 | 67380/68255 ✓ | 6.2258 (termini yok, kıyaslanmaz) |
| pepstats/multi_notermini | RAND3 | 8.2003 | 8.2004 ✓ | 1.5 | 1.5 ✓ | 6850.93 | 6850.87 ✓ | 6990/7115 | 6990/7115 ✓ | 7.9512 (termini yok, kıyaslanmaz) |
| pepstats/odd_residues | ODD_RESIDUES | 5.5081 | 5.5082 ✓ | -1.0 | -1.0 ✓ | 5285.6 | ProtParam belirsiz kalıntıyı reddetti | 13980/14105 | ProtParam belirsiz kalıntıyı reddetti | ProtParam belirsiz kalıntıyı reddetti |
| iep/lysozyme_default | LYSC_HUMAN | 9.3229 | 9.3229 ✓ | — | — | — | 16536.85 | — | 36440/36940 | 9.3804 (+0.057) |
| iep/ubiquitin_step01 | UBIQ_HUMAN | 7.0114 | 7.0115 ✓ | — | — | — | 8564.74 | — | 1490/1490 | 6.5616 (-0.450) |
| iep/multi | RAND1 | 4.6982 | 4.6983 ✓ | — | — | — | 14539.28 | — | 50420/50545 | 4.9444 (+0.246) |
| iep/multi | RAND2 | 6.6657 | 6.6657 ✓ | — | — | — | 34559.09 | — | 67380/68255 | 6.2258 (-0.440) |
| iep/multi | RAND3 | 7.7209 | 7.7209 ✓ | — | — | — | 6850.87 | — | 6990/7115 | 7.9512 (+0.230) |

Kapsam dışı (model parametreleri değiştiriyor):
- `iep/modified`: amino/lysinemodified parameters change the charge model
- `iep/lysozyme_ss4_step005`: disulphides=4 removes Cys from the titration
