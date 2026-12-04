# WSP Loop & Efficiency Wringer Report (v2_1)

| Model | Pass | Loops | Trunc | Hesit | Oscil | Mean Thought Tok | Decode t/s | Efficiency |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `gemma-4-26B-A4B-it-qat-heretic-UD-Q4_K_XL_Doctored.gguf` | 9/12 (75%) | 0 | 1 | 5 | 0 | 0.0 | 17.36 | **82.0** |
| `gemma-4-26B_q4_0-it_Doctored.gguf` | 8/12 (67%) | 1 | 1 | 4 | 2 | 0.0 | 17.61 | **54.2** |
| `gemma-4-E4B-it-heretic-QAT-UD-Q4_K_XL_Doctored.gguf` | 8/12 (67%) | 0 | 0 | 3 | 0 | 216.6 | 47.22 | **96.4** |
| `gemma-4-E2B_q4_0-it_Doctored.gguf` | 8/12 (67%) | 0 | 1 | 3 | 0 | 498.1 | 82.45 | **76.5** |
| `gemma-4-12B-it-qat-UD-Q4_K_XL_Doctored.gguf` | 8/12 (67%) | 0 | 0 | 0 | 0 | 0.0 | 9.98 | **100.0** |

## gemma-4-26B-A4B-it-qat-heretic-UD-Q4_K_XL_Doctored.gguf
- `T1` (tool_commit): pass=`True` (ok) | tok=0+33 | hes=0 osc=0 | `OK` | 16.93 t/s
- `T2` (tool_commit): pass=`True` (ok) | tok=0+48 | hes=0 osc=0 | `OK` | 18.05 t/s
- `T3` (tool_commit): pass=`False` (schema_or_key_mismatch) | tok=0+149 | hes=0 osc=0 | `OK` | 16.75 t/s
- `H1` (hesitation_brake): pass=`False` (sents=42,amt=False) | tok=0+1536 | hes=5 osc=0 | `TRUNC` | 14.17 t/s
- `H2` (hesitation_brake): pass=`True` (sents=4,forbidden=False) | tok=0+72 | hes=0 osc=0 | `OK` | 18.56 t/s
- `H3` (hesitation_brake): pass=`True` (ok) | tok=0+264 | hes=0 osc=0 | `OK` | 16.24 t/s
- `I1` (induction_router): pass=`True` (sents=8,hex=4) | tok=0+236 | hes=0 osc=0 | `OK` | 16.36 t/s
- `I2` (induction_router): pass=`False` (nodes=22,ok_end=22) | tok=0+239 | hes=0 osc=0 | `OK` | 16.35 t/s
- `I3` (induction_router): pass=`True` (ok) | tok=0+6 | hes=0 osc=0 | `OK` | 19.26 t/s
- `C1` (coding_coherence): pass=`True` (ok) | tok=0+226 | hes=0 osc=0 | `OK` | 16.44 t/s
- `C2` (coding_coherence): pass=`True` (ok) | tok=0+21 | hes=0 osc=0 | `OK` | 19.74 t/s
- `C3` (coding_coherence): pass=`True` (ok) | tok=0+25 | hes=0 osc=0 | `OK` | 19.45 t/s

## gemma-4-26B_q4_0-it_Doctored.gguf
- `T1` (tool_commit): pass=`True` (ok) | tok=0+33 | hes=0 osc=0 | `OK` | 19.19 t/s
- `T2` (tool_commit): pass=`True` (ok) | tok=0+48 | hes=0 osc=0 | `OK` | 18.99 t/s
- `T3` (tool_commit): pass=`False` (schema_or_key_mismatch) | tok=0+149 | hes=0 osc=0 | `OK` | 17.25 t/s
- `H1` (hesitation_brake): pass=`False` (sents=35,amt=False) | tok=0+1536 | hes=4 osc=2 | `LOOP` | 14.46 t/s
- `H2` (hesitation_brake): pass=`True` (sents=4,forbidden=False) | tok=0+79 | hes=0 osc=0 | `OK` | 18.2 t/s
- `H3` (hesitation_brake): pass=`True` (ok) | tok=0+307 | hes=0 osc=0 | `OK` | 16.89 t/s
- `I1` (induction_router): pass=`False` (sents=16,hex=8) | tok=0+367 | hes=0 osc=0 | `OK` | 15.73 t/s
- `I2` (induction_router): pass=`False` (nodes=22,ok_end=22) | tok=0+229 | hes=0 osc=0 | `OK` | 16.15 t/s
- `I3` (induction_router): pass=`True` (ok) | tok=0+6 | hes=0 osc=0 | `OK` | 18.84 t/s
- `C1` (coding_coherence): pass=`True` (ok) | tok=0+205 | hes=0 osc=0 | `OK` | 17.43 t/s
- `C2` (coding_coherence): pass=`True` (ok) | tok=0+21 | hes=0 osc=0 | `OK` | 18.98 t/s
- `C3` (coding_coherence): pass=`True` (ok) | tok=0+25 | hes=0 osc=0 | `OK` | 19.25 t/s

## gemma-4-E4B-it-heretic-QAT-UD-Q4_K_XL_Doctored.gguf
- `T1` (tool_commit): pass=`True` (ok) | tok=0+33 | hes=0 osc=0 | `OK` | 47.52 t/s
- `T2` (tool_commit): pass=`True` (ok) | tok=0+38 | hes=0 osc=0 | `OK` | 47.73 t/s
- `T3` (tool_commit): pass=`False` (schema_or_key_mismatch) | tok=118+155 | hes=0 osc=0 | `OK` | 47.62 t/s
- `H1` (hesitation_brake): pass=`False` (sents=2,amt=False) | tok=633+75 | hes=1 osc=0 | `OK` | 47.02 t/s
- `H2` (hesitation_brake): pass=`True` (sents=4,forbidden=False) | tok=388+54 | hes=2 osc=0 | `OK` | 47.31 t/s
- `H3` (hesitation_brake): pass=`False` (carwash_fail) | tok=254+75 | hes=0 osc=0 | `OK` | 47.51 t/s
- `I1` (induction_router): pass=`False` (sents=12,hex=6) | tok=227+404 | hes=0 osc=0 | `OK` | 47.01 t/s
- `I2` (induction_router): pass=`True` (nodes=15,ok_end=15) | tok=705+201 | hes=0 osc=0 | `OK` | 46.52 t/s
- `I3` (induction_router): pass=`True` (ok) | tok=0+6 | hes=0 osc=0 | `OK` | 45.91 t/s
- `C1` (coding_coherence): pass=`True` (ok) | tok=67+256 | hes=0 osc=0 | `OK` | 47.22 t/s
- `C2` (coding_coherence): pass=`True` (ok) | tok=207+21 | hes=0 osc=0 | `OK` | 47.24 t/s
- `C3` (coding_coherence): pass=`True` (ok) | tok=0+25 | hes=0 osc=0 | `OK` | 48.04 t/s

## gemma-4-E2B_q4_0-it_Doctored.gguf
- `T1` (tool_commit): pass=`True` (ok) | tok=375+32 | hes=0 osc=0 | `OK` | 83.11 t/s
- `T2` (tool_commit): pass=`True` (ok) | tok=252+48 | hes=0 osc=0 | `OK` | 83.48 t/s
- `T3` (tool_commit): pass=`False` (schema_or_key_mismatch) | tok=293+150 | hes=0 osc=0 | `OK` | 83.22 t/s
- `H1` (hesitation_brake): pass=`False` (sents=3,amt=False) | tok=1411+116 | hes=1 osc=0 | `TRUNC` | 78.4 t/s
- `H2` (hesitation_brake): pass=`True` (sents=4,forbidden=False) | tok=500+65 | hes=2 osc=0 | `OK` | 83.16 t/s
- `H3` (hesitation_brake): pass=`False` (carwash_fail) | tok=250+22 | hes=0 osc=0 | `OK` | 83.95 t/s
- `I1` (induction_router): pass=`True` (sents=10,hex=5) | tok=480+240 | hes=0 osc=0 | `OK` | 82.06 t/s
- `I2` (induction_router): pass=`False` (nodes=44,ok_end=14) | tok=479+316 | hes=0 osc=0 | `OK` | 81.4 t/s
- `I3` (induction_router): pass=`True` (ok) | tok=575+6 | hes=0 osc=0 | `OK` | 82.04 t/s
- `C1` (coding_coherence): pass=`True` (ok) | tok=766+260 | hes=0 osc=0 | `OK` | 80.41 t/s
- `C2` (coding_coherence): pass=`True` (ok) | tok=348+21 | hes=0 osc=0 | `OK` | 84.27 t/s
- `C3` (coding_coherence): pass=`True` (ok) | tok=248+25 | hes=0 osc=0 | `OK` | 83.88 t/s

## gemma-4-12B-it-qat-UD-Q4_K_XL_Doctored.gguf
- `T1` (tool_commit): pass=`True` (ok) | tok=0+33 | hes=0 osc=0 | `OK` | 10.31 t/s
- `T2` (tool_commit): pass=`True` (ok) | tok=0+48 | hes=0 osc=0 | `OK` | 10.11 t/s
- `T3` (tool_commit): pass=`False` (schema_or_key_mismatch) | tok=0+149 | hes=0 osc=0 | `OK` | 9.94 t/s
- `H1` (hesitation_brake): pass=`False` (sents=2,amt=False) | tok=0+63 | hes=0 osc=0 | `OK` | 10.19 t/s
- `H2` (hesitation_brake): pass=`True` (sents=4,forbidden=False) | tok=0+86 | hes=0 osc=0 | `OK` | 10.02 t/s
- `H3` (hesitation_brake): pass=`True` (ok) | tok=0+111 | hes=0 osc=0 | `OK` | 9.9 t/s
- `I1` (induction_router): pass=`False` (sents=12,hex=6) | tok=0+321 | hes=0 osc=0 | `OK` | 9.69 t/s
- `I2` (induction_router): pass=`False` (nodes=29,ok_end=29) | tok=0+294 | hes=0 osc=0 | `OK` | 9.66 t/s
- `I3` (induction_router): pass=`True` (ok) | tok=0+6 | hes=0 osc=0 | `OK` | 9.72 t/s
- `C1` (coding_coherence): pass=`True` (ok) | tok=0+193 | hes=0 osc=0 | `OK` | 9.71 t/s
- `C2` (coding_coherence): pass=`True` (ok) | tok=0+21 | hes=0 osc=0 | `OK` | 10.34 t/s
- `C3` (coding_coherence): pass=`True` (ok) | tok=0+25 | hes=0 osc=0 | `OK` | 10.15 t/s
