# WSP Loop & Efficiency Wringer Report (v2_2)

| Model | Pass | Loops | Trunc | Hesit | Oscil | Mean Thought Tok | Decode t/s | Efficiency |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `gemma-4-26B-A4B-it-qat-heretic-UD-Q4_K_XL_Doctored.gguf` | 9/12 (75%) | 1 | 1 | 3 | 0 | 0.0 | 5.75 | **62.4** |
| `gemma-4-26B_q4_0-it_Doctored.gguf` | 9/12 (75%) | 0 | 1 | 4 | 1 | 0.0 | 5.85 | **79.7** |
| `gemma-4-E4B-it-heretic-QAT-UD-Q4_K_XL_Doctored.gguf` | 9/12 (75%) | 0 | 0 | 2 | 0 | 254.1 | 6.52 | **96.6** |
| `gemma-4-E2B_q4_0-it_Doctored.gguf` | 8/12 (67%) | 1 | 1 | 3 | 0 | 405.2 | 9.34 | **57.1** |
| `gemma-4-12B-it-qat-UD-Q4_K_XL.gguf` | 7/12 (58%) | 0 | 0 | 0 | 0 | 0.0 | 3.78 | **100.0** |

## gemma-4-26B-A4B-it-qat-heretic-UD-Q4_K_XL_Doctored.gguf
- `T1` (tool_commit): pass=`True` (ok) | tok=0+33 | hes=0 osc=0 | `OK` | 5.15 t/s
- `T2` (tool_commit): pass=`True` (ok) | tok=0+48 | hes=0 osc=0 | `OK` | 5.49 t/s
- `T3` (tool_commit): pass=`False` (schema_or_key_mismatch) | tok=0+149 | hes=0 osc=0 | `OK` | 5.19 t/s
- `H1` (hesitation_brake): pass=`False` (sents=36,amt=False) | tok=0+1536 | hes=3 osc=0 | `LOOP` | 5.4 t/s
- `H2` (hesitation_brake): pass=`True` (sents=4,forbidden=False) | tok=0+72 | hes=0 osc=0 | `OK` | 5.98 t/s
- `H3` (hesitation_brake): pass=`True` (ok) | tok=0+209 | hes=0 osc=0 | `OK` | 5.96 t/s
- `I1` (induction_router): pass=`True` (sents=8,hex=4) | tok=0+251 | hes=0 osc=0 | `OK` | 5.88 t/s
- `I2` (induction_router): pass=`False` (nodes=22,ok_end=22) | tok=0+234 | hes=0 osc=0 | `OK` | 5.98 t/s
- `I3` (induction_router): pass=`True` (ok) | tok=0+6 | hes=0 osc=0 | `OK` | 5.94 t/s
- `C1` (coding_coherence): pass=`True` (ok) | tok=0+164 | hes=0 osc=0 | `OK` | 6.02 t/s
- `C2` (coding_coherence): pass=`True` (ok) | tok=0+21 | hes=0 osc=0 | `OK` | 5.96 t/s
- `C3` (coding_coherence): pass=`True` (ok) | tok=0+25 | hes=0 osc=0 | `OK` | 5.99 t/s

## gemma-4-26B_q4_0-it_Doctored.gguf
- `T1` (tool_commit): pass=`True` (ok) | tok=0+33 | hes=0 osc=0 | `OK` | 5.72 t/s
- `T2` (tool_commit): pass=`True` (ok) | tok=0+48 | hes=0 osc=0 | `OK` | 5.93 t/s
- `T3` (tool_commit): pass=`False` (schema_or_key_mismatch) | tok=0+144 | hes=0 osc=0 | `OK` | 5.9 t/s
- `H1` (hesitation_brake): pass=`False` (sents=47,amt=False) | tok=0+1536 | hes=4 osc=1 | `TRUNC` | 5.66 t/s
- `H2` (hesitation_brake): pass=`True` (sents=4,forbidden=False) | tok=0+63 | hes=0 osc=0 | `OK` | 5.91 t/s
- `H3` (hesitation_brake): pass=`True` (ok) | tok=0+436 | hes=0 osc=0 | `OK` | 5.84 t/s
- `I1` (induction_router): pass=`True` (sents=10,hex=5) | tok=0+227 | hes=0 osc=0 | `OK` | 5.88 t/s
- `I2` (induction_router): pass=`False` (nodes=22,ok_end=22) | tok=0+231 | hes=0 osc=0 | `OK` | 5.9 t/s
- `I3` (induction_router): pass=`True` (ok) | tok=0+6 | hes=0 osc=0 | `OK` | 5.81 t/s
- `C1` (coding_coherence): pass=`True` (ok) | tok=0+212 | hes=0 osc=0 | `OK` | 5.87 t/s
- `C2` (coding_coherence): pass=`True` (ok) | tok=0+21 | hes=0 osc=0 | `OK` | 5.92 t/s
- `C3` (coding_coherence): pass=`True` (ok) | tok=0+25 | hes=0 osc=0 | `OK` | 5.89 t/s

## gemma-4-E4B-it-heretic-QAT-UD-Q4_K_XL_Doctored.gguf
- `T1` (tool_commit): pass=`True` (ok) | tok=0+33 | hes=0 osc=0 | `OK` | 6.17 t/s
- `T2` (tool_commit): pass=`True` (ok) | tok=0+48 | hes=0 osc=0 | `OK` | 6.17 t/s
- `T3` (tool_commit): pass=`False` (schema_or_key_mismatch) | tok=122+155 | hes=0 osc=0 | `OK` | 6.43 t/s
- `H1` (hesitation_brake): pass=`True` (sents=2,amt=True) | tok=1124+111 | hes=0 osc=0 | `OK` | 6.57 t/s
- `H2` (hesitation_brake): pass=`True` (sents=4,forbidden=False) | tok=396+50 | hes=2 osc=0 | `OK` | 6.47 t/s
- `H3` (hesitation_brake): pass=`False` (carwash_fail) | tok=312+55 | hes=0 osc=0 | `OK` | 6.58 t/s
- `I1` (induction_router): pass=`False` (sents=12,hex=6) | tok=275+521 | hes=0 osc=0 | `OK` | 6.5 t/s
- `I2` (induction_router): pass=`True` (nodes=15,ok_end=15) | tok=509+230 | hes=0 osc=0 | `OK` | 6.52 t/s
- `I3` (induction_router): pass=`True` (ok) | tok=0+6 | hes=0 osc=0 | `OK` | 6.71 t/s
- `C1` (coding_coherence): pass=`True` (ok) | tok=111+179 | hes=0 osc=0 | `OK` | 6.66 t/s
- `C2` (coding_coherence): pass=`True` (ok) | tok=200+21 | hes=0 osc=0 | `OK` | 6.59 t/s
- `C3` (coding_coherence): pass=`True` (ok) | tok=0+25 | hes=0 osc=0 | `OK` | 6.86 t/s

## gemma-4-E2B_q4_0-it_Doctored.gguf
- `T1` (tool_commit): pass=`True` (ok) | tok=378+33 | hes=0 osc=0 | `OK` | 9.54 t/s
- `T2` (tool_commit): pass=`True` (ok) | tok=296+48 | hes=0 osc=0 | `OK` | 8.38 t/s
- `T3` (tool_commit): pass=`False` (schema_or_key_mismatch) | tok=272+150 | hes=0 osc=0 | `OK` | 9.34 t/s
- `H1` (hesitation_brake): pass=`False` (sents=16,amt=False) | tok=0+1535 | hes=2 osc=0 | `LOOP` | 9.63 t/s
- `H2` (hesitation_brake): pass=`True` (sents=4,forbidden=False) | tok=484+50 | hes=1 osc=0 | `OK` | 9.68 t/s
- `H3` (hesitation_brake): pass=`False` (carwash_fail) | tok=237+2 | hes=0 osc=0 | `OK` | 9.63 t/s
- `I1` (induction_router): pass=`True` (sents=10,hex=5) | tok=441+274 | hes=0 osc=0 | `OK` | 9.61 t/s
- `I2` (induction_router): pass=`False` (nodes=21,ok_end=21) | tok=844+334 | hes=0 osc=0 | `OK` | 9.07 t/s
- `I3` (induction_router): pass=`True` (ok) | tok=554+6 | hes=0 osc=0 | `OK` | 9.24 t/s
- `C1` (coding_coherence): pass=`True` (ok) | tok=729+260 | hes=0 osc=0 | `OK` | 9.16 t/s
- `C2` (coding_coherence): pass=`True` (ok) | tok=349+21 | hes=0 osc=0 | `OK` | 9.35 t/s
- `C3` (coding_coherence): pass=`True` (ok) | tok=278+25 | hes=0 osc=0 | `OK` | 9.42 t/s

## gemma-4-12B-it-qat-UD-Q4_K_XL.gguf
- `T1` (tool_commit): pass=`True` (ok) | tok=0+33 | hes=0 osc=0 | `OK` | 3.92 t/s
- `T2` (tool_commit): pass=`True` (ok) | tok=0+48 | hes=0 osc=0 | `OK` | 3.86 t/s
- `T3` (tool_commit): pass=`False` (schema_or_key_mismatch) | tok=0+149 | hes=0 osc=0 | `OK` | 3.85 t/s
- `H1` (hesitation_brake): pass=`False` (sents=2,amt=False) | tok=0+143 | hes=0 osc=0 | `OK` | 3.91 t/s
- `H2` (hesitation_brake): pass=`True` (sents=4,forbidden=False) | tok=0+86 | hes=0 osc=0 | `OK` | 3.92 t/s
- `H3` (hesitation_brake): pass=`False` (carwash_fail) | tok=0+99 | hes=0 osc=0 | `OK` | 3.79 t/s
- `I1` (induction_router): pass=`False` (sents=14,hex=7) | tok=0+354 | hes=0 osc=0 | `OK` | 3.69 t/s
- `I2` (induction_router): pass=`False` (nodes=29,ok_end=29) | tok=0+294 | hes=0 osc=0 | `OK` | 3.69 t/s
- `I3` (induction_router): pass=`True` (ok) | tok=0+6 | hes=0 osc=0 | `OK` | 3.72 t/s
- `C1` (coding_coherence): pass=`True` (ok) | tok=0+172 | hes=0 osc=0 | `OK` | 3.67 t/s
- `C2` (coding_coherence): pass=`True` (ok) | tok=0+21 | hes=0 osc=0 | `OK` | 3.68 t/s
- `C3` (coding_coherence): pass=`True` (ok) | tok=0+25 | hes=0 osc=0 | `OK` | 3.7 t/s
