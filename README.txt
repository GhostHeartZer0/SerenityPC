========================================================================
SERENITY PC LOCAL LEGACY - QUICK SETUP GUIDE (GTX 1050 Ti & Legacy GPUs)
========================================================================

SYSTEM REQUIREMENTS:
 - Windows 10 (64-bit)
 - NVIDIA GPU (GTX 1050 Ti / sm_61 / sm_50 or newer)
 - Python installed

------------------------------------------------------------------------
STEP 1: INSTALL CUDA (If not already installed)
------------------------------------------------------------------------
 Install CUDA 12.x from NVIDIA (runtime DLLs shipped in Misc\CUDA
 are picked up automatically by run.bat when present):
   https://developer.nvidia.com/cuda-12-toolkit-download

 (An NVIDIA driver R525+ alone is enough for CUDA engine wheels;
  setup.py verifies the driver version automatically and falls
  back to the CPU engine on older drivers/GPUs.)

------------------------------------------------------------------------
STEP 2: RUN SETUP & LAUNCH
------------------------------------------------------------------------
 Double-click:
   run.bat

 What happens automatically:
  1. Creates `.venv` environment.
  2. Installs the inference engine: local `wheels/` when present AND
   pre-AVX2-safe (VEX-scanned), else pinned release wheel / source
   build / PyPI fallback.
  3. Creates desktop shortcut.
  4. Launches SerenityPC main application.

------------------------------------------------------------------------
TROUBLESHOOTING & MANUAL SETUP
------------------------------------------------------------------------
 If you ever need to re-run setup or rebuild:
   python setup.py

