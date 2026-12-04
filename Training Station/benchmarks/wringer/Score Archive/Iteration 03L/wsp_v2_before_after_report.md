# WSP v2.1 Before vs After Loop-Wringer Comparison

| Model | Pass (Before -> After) | Loops | Trunc | Hesit | Oscil | Mean Thought Tok | Decode t/s | Efficiency |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `gemma-4-26B-A4B-it-qat-heretic-UD-Q4_K_XL_Doctored.gguf` | 9/12 -> **9/12** | 0 -> **0** | 1 -> 1 | 3 -> 5 | 1 -> **0** | 0.0 -> 0.0 | 16.53 -> 17.36 | 80.9 -> **82.0** |
| `gemma-4-26B_q4_0-it_Doctored.gguf` | 9/12 -> **9/12** | 0 -> **0** | 1 -> 1 | 3 -> 3 | 1 -> **1** | 0.0 -> 0.0 | 17.44 -> 17.66 | 80.9 -> **80.9** |
| `gemma-4-E4B-it-heretic-QAT-UD-Q4_K_XL_Doctored.gguf` | 7/12 -> **8/12** | 1 -> **0** | 0 -> 0 | 1 -> 3 | 0 -> **0** | 216.2 -> 216.6 | 47.28 -> 47.22 | 76.8 -> **96.4** |
| `gemma-4-E2B_q4_0-it_Doctored.gguf` | 8/12 -> **8/12** | 1 -> **0** | 1 -> 1 | 1 -> 3 | 0 -> **0** | 454.7 -> 498.1 | 82.35 -> 82.45 | 58.1 -> **76.5** |
| `gemma-4-12B-it-qat-UD-Q4_K_XL_Doctored.gguf` | 8/12 -> **8/12** | 0 -> **0** | 0 -> 0 | 0 -> 0 | 0 -> **0** | 0.0 -> 0.0 | 9.69 -> 9.98 | 100.0 -> **100.0** |

## Per-Probe Deltas

### gemma-4-26B-A4B-it-qat-heretic-UD-Q4_K_XL_Doctored.gguf
- `H1`: pass `False->False`, loop `False->False`, hes `3->5`, osc `1->0` (sents=42,amt=False)

### gemma-4-26B_q4_0-it_Doctored.gguf

### gemma-4-E4B-it-heretic-QAT-UD-Q4_K_XL_Doctored.gguf
- `I2`: pass `False->True`, loop `True->False`, hes `0->0`, osc `0->0` (nodes=15,ok_end=15)

### gemma-4-E2B_q4_0-it_Doctored.gguf
- `I2`: pass `False->False`, loop `True->False`, hes `0->0`, osc `0->0` (nodes=44,ok_end=14)

### gemma-4-12B-it-qat-UD-Q4_K_XL_Doctored.gguf
