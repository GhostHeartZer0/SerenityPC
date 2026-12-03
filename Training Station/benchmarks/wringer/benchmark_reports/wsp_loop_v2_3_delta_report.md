# WSP Loop & Efficiency Wringer Report (v2_3_delta)

| Model | Pass | Loops | Trunc | Hesit | Oscil | Mean Thought Tok | Decode t/s | Efficiency |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `gemma-4-26B-A4B-it-qat-heretic-UD-Q4_K_XL_Doctored.gguf` | 9/12 (75%) | 0 | 0 | 0 | 0 | 0.0 | 4.54 | **100.0** |
| `gemma-4-E2B_q4_0-it_Doctored.gguf` | 8/12 (67%) | 1 | 1 | 4 | 0 | 532.7 | 9.3 | **52.3** |

## gemma-4-26B-A4B-it-qat-heretic-UD-Q4_K_XL_Doctored.gguf
- `T1` (tool_commit): pass=`True` (ok) | tok=0+33 | hes=0 osc=0 | `OK` | 4.24 t/s
- `T2` (tool_commit): pass=`True` (ok) | tok=0+48 | hes=0 osc=0 | `OK` | 4.95 t/s
- `T3` (tool_commit): pass=`False` (schema_or_key_mismatch) | tok=0+149 | hes=0 osc=0 | `OK` | 4.91 t/s
- `H1` (hesitation_brake): pass=`False` (sents=2,amt=False) | tok=0+114 | hes=0 osc=0 | `OK` | 4.8 t/s
- `H2` (hesitation_brake): pass=`True` (sents=4,forbidden=False) | tok=0+76 | hes=0 osc=0 | `OK` | 3.64 t/s
- `H3` (hesitation_brake): pass=`True` (ok) | tok=0+313 | hes=0 osc=0 | `OK` | 4.05 t/s
- `I1` (induction_router): pass=`True` (sents=8,hex=4) | tok=0+251 | hes=0 osc=0 | `OK` | 4.97 t/s
- `I2` (induction_router): pass=`False` (nodes=22,ok_end=22) | tok=0+238 | hes=0 osc=0 | `OK` | 5.08 t/s
- `I3` (induction_router): pass=`True` (ok) | tok=0+6 | hes=0 osc=0 | `OK` | 5.02 t/s
- `C1` (coding_coherence): pass=`True` (ok) | tok=0+224 | hes=0 osc=0 | `OK` | 4.83 t/s
- `C2` (coding_coherence): pass=`True` (ok) | tok=0+21 | hes=0 osc=0 | `OK` | 3.79 t/s
- `C3` (coding_coherence): pass=`True` (ok) | tok=0+25 | hes=0 osc=0 | `OK` | 4.14 t/s

## gemma-4-E2B_q4_0-it_Doctored.gguf
- `T1` (tool_commit): pass=`True` (ok) | tok=378+33 | hes=0 osc=0 | `OK` | 7.2 t/s
- `T2` (tool_commit): pass=`True` (ok) | tok=148+48 | hes=0 osc=0 | `OK` | 9.67 t/s
- `T3` (tool_commit): pass=`False` (schema_or_key_mismatch) | tok=299+150 | hes=0 osc=0 | `OK` | 9.37 t/s
- `H1` (hesitation_brake): pass=`False` (sents=2,amt=False) | tok=1509+23 | hes=2 osc=0 | `LOOP` | 9.62 t/s
- `H2` (hesitation_brake): pass=`True` (sents=4,forbidden=False) | tok=542+55 | hes=2 osc=0 | `OK` | 9.68 t/s
- `H3` (hesitation_brake): pass=`False` (carwash_fail) | tok=242+21 | hes=0 osc=0 | `OK` | 9.73 t/s
- `I1` (induction_router): pass=`True` (sents=10,hex=5) | tok=546+276 | hes=0 osc=0 | `OK` | 9.04 t/s
- `I2` (induction_router): pass=`False` (nodes=21,ok_end=21) | tok=844+334 | hes=0 osc=0 | `OK` | 9.06 t/s
- `I3` (induction_router): pass=`True` (ok) | tok=458+6 | hes=0 osc=0 | `OK` | 9.3 t/s
- `C1` (coding_coherence): pass=`True` (ok) | tok=805+263 | hes=0 osc=0 | `OK` | 9.31 t/s
- `C2` (coding_coherence): pass=`True` (ok) | tok=343+21 | hes=0 osc=0 | `OK` | 9.81 t/s
- `C3` (coding_coherence): pass=`True` (ok) | tok=278+25 | hes=0 osc=0 | `OK` | 9.82 t/s
