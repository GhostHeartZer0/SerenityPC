import sys
from Wringer import WringerFramework
print("Framework imported")
try:
    wf = WringerFramework(test_bank_path="Training Station/benchmarks/wringer/custom_test_banks/wsp_loop_wringer.json")
    print("Framework initialized")
except Exception as e:
    print(f"Error: {e}")
