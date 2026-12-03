# WSP Loop & Efficiency Wringer Report (v2_4_e2b)

| Model | Pass | Loops | Trunc | Hesit | Oscil | Mean Thought Tok | Decode t/s | Efficiency |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `gemma-4-E2B_q4_0-it_Doctored.gguf` | 9/12 (75%) | 1 | 1 | 3 | 0 | 402.8 | 9.0 | **57.2** |

## gemma-4-E2B_q4_0-it_Doctored.gguf
- `T1` (tool_commit): pass=`True` (ok) | tok=346+33 | hes=0 osc=0 | `OK` | 8.16 t/s
- `T2` (tool_commit): pass=`True` (ok) | tok=148+48 | hes=0 osc=0 | `OK` | 7.09 t/s
- `T3` (tool_commit): pass=`True` (ok) | tok=438+93 | hes=0 osc=0 | `OK` | 6.75 t/s
- `H1` (hesitation_brake): pass=`False` (sents=10,amt=False) | tok=0+1536 | hes=1 osc=0 | `LOOP` | 9.06 t/s
- `H2` (hesitation_brake): pass=`True` (sents=4,forbidden=False) | tok=496+51 | hes=2 osc=0 | `OK` | 9.45 t/s
- `H3` (hesitation_brake): pass=`False` (carwash_fail) | tok=239+19 | hes=0 osc=0 | `OK` | 9.69 t/s
- `I1` (induction_router): pass=`True` (sents=10,hex=5) | tok=448+286 | hes=0 osc=0 | `OK` | 9.61 t/s
- `I2` (induction_router): pass=`False` (nodes=21,ok_end=21) | tok=844+334 | hes=0 osc=0 | `OK` | 9.57 t/s
- `I3` (induction_router): pass=`True` (ok) | tok=537+6 | hes=0 osc=0 | `OK` | 9.6 t/s
- `C1` (coding_coherence): pass=`True` (ok) | tok=711+260 | hes=0 osc=0 | `OK` | 9.62 t/s
- `C2` (coding_coherence): pass=`True` (ok) | tok=349+21 | hes=0 osc=0 | `OK` | 9.69 t/s
- `C3` (coding_coherence): pass=`True` (ok) | tok=278+25 | hes=0 osc=0 | `OK` | 9.73 t/s
