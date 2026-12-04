# RTX 3050 6GB OC GPU-Unlock Prefill Comparison

## Family: E2B

| Model | Run Type | Locked Prefill Avg (t/s) | Unlocked Prefill Avg (t/s) | Change (+-%) | Locked Range (Min-Max) | Unlocked Range (Min-Max) | Locked Overall Avg | Unlocked Overall Avg |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| gemma-4-E2B_q4_0 | Standard Wringer (8-lvl) | 2149.28 | 1753.04 | -18.44% | 2077.82 - 2275.29 | 1093.56 - 2171.52 | 86.32 | 83.63 |
| gemma-4-E2B_q4_0 | Massive Context (4-lvl) | 5436.43 | 4913.74 | -9.61% | 4831.83 - 5811.92 | 4309.37 - 5297.46 | 334.20 | 301.63 |

## Family: E4B

| Model | Run Type | Locked Prefill Avg (t/s) | Unlocked Prefill Avg (t/s) | Change (+-%) | Locked Range (Min-Max) | Unlocked Range (Min-Max) | Locked Overall Avg | Unlocked Overall Avg |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| gemma-4-E4B-heretic-QAT-UD-Q4_K_XL | Standard Wringer (8-lvl) | 965.52 | 944.22 | -2.21% | 774.45 - 1148.50 | 564.53 - 1223.84 | 47.59 | 54.92 |
| gemma-4-E4B-heretic-QAT-UD-Q4_K_XL | Massive Context (4-lvl) | 2429.86 | 2179.38 | -10.31% | 2236.88 - 2553.78 | 2015.71 - 2282.35 | 218.08 | 195.92 |

## Family: 12B

| Model | Run Type | Locked Prefill Avg (t/s) | Unlocked Prefill Avg (t/s) | Change (+-%) | Locked Range (Min-Max) | Unlocked Range (Min-Max) | Locked Overall Avg | Unlocked Overall Avg |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| gemma-4-12B-qat-UD-Q4_K_XL | Standard Wringer (8-lvl) | 90.36 | **95.20** | +5.35% | 57.50 - 120.14 | 61.16 - 135.09 | 10.71 | 11.01 |
| gemma-4-12B-qat-UD-Q4_K_XL | Massive Context (4-lvl) | 465.24 | 440.94 | -5.22% | 443.35 - 485.74 | 359.74 - 492.49 | 321.77 | 285.18 |

## Family: 26B

| Model | Run Type | Locked Prefill Avg (t/s) | Unlocked Prefill Avg (t/s) | Change (+-%) | Locked Range (Min-Max) | Unlocked Range (Min-Max) | Locked Overall Avg | Unlocked Overall Avg |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| gemma-4-26B_q4_0 | Standard Wringer (8-lvl) | 77.94 | 43.68 | -43.95% | 75.30 - 79.92 | 26.61 - 59.18 | 17.43 | 16.95 |
| gemma-4-26B_q4_0 | Massive Context (4-lvl) | 341.85 | 319.49 | -6.54% | 313.65 - 362.78 | 298.16 - 355.73 | 291.97 | 259.42 |

## Family: 26B-Heretic

| Model | Run Type | Locked Prefill Avg (t/s) | Unlocked Prefill Avg (t/s) | Change (+-%) | Locked Range (Min-Max) | Unlocked Range (Min-Max) | Locked Overall Avg | Unlocked Overall Avg |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| gemma-4-26B-A4B-qat-heretic-UD-Q4_K_XL | Standard Wringer (8-lvl) | 79.67 | 42.99 | -46.04% | 76.26 - 85.61 | 25.15 - 59.91 | 17.85 | 16.04 |
| gemma-4-26B-A4B-qat-heretic-UD-Q4_K_XL | Massive Context (4-lvl) | 341.55 | 335.34 | -1.82% | 315.42 - 363.58 | 301.91 - 355.48 | 285.27 | 280.82 |
