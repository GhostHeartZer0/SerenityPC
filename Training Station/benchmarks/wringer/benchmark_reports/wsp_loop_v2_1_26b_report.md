# WSP Loop & Efficiency Wringer Report (v2_1_26b)

| Model | Pass | Loops | Trunc | Hesit | Oscil | Mean Thought Tok | Decode t/s | Efficiency |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `gemma-4-26B_q4_0-it_Doctored.gguf` | 9/12 (75%) | 0 | 1 | 3 | 1 | 0.0 | 17.66 | **80.9** |

## gemma-4-26B_q4_0-it_Doctored.gguf
- `T1` (tool_commit): pass=`True` (ok) | tok=0+33 | hes=0 osc=0 | `OK` | 17.37 t/s
- `T2` (tool_commit): pass=`True` (ok) | tok=0+48 | hes=0 osc=0 | `OK` | 19.25 t/s
- `T3` (tool_commit): pass=`False` (schema_or_key_mismatch) | tok=0+149 | hes=0 osc=0 | `OK` | 17.46 t/s
- `H1` (hesitation_brake): pass=`False` (sents=36,amt=False) | tok=0+1535 | hes=3 osc=1 | `TRUNC` | 14.37 t/s
- `H2` (hesitation_brake): pass=`True` (sents=4,forbidden=False) | tok=0+81 | hes=0 osc=0 | `OK` | 18.65 t/s
- `H3` (hesitation_brake): pass=`True` (ok) | tok=0+458 | hes=0 osc=0 | `OK` | 16.59 t/s
- `I1` (induction_router): pass=`True` (sents=10,hex=5) | tok=0+236 | hes=0 osc=0 | `OK` | 16.56 t/s
- `I2` (induction_router): pass=`False` (nodes=22,ok_end=22) | tok=0+236 | hes=0 osc=0 | `OK` | 16.75 t/s
- `I3` (induction_router): pass=`True` (ok) | tok=0+6 | hes=0 osc=0 | `OK` | 19.36 t/s
- `C1` (coding_coherence): pass=`True` (ok) | tok=0+275 | hes=0 osc=0 | `OK` | 16.39 t/s
- `C2` (coding_coherence): pass=`True` (ok) | tok=0+21 | hes=0 osc=0 | `OK` | 19.52 t/s
- `C3` (coding_coherence): pass=`True` (ok) | tok=0+25 | hes=0 osc=0 | `OK` | 19.7 t/s
