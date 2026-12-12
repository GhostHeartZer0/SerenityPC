import threading
import time
import traceback
import sys
import os

class UIWatchdog(threading.Thread):
    """
    A background thread that monitors the responsiveness of the main Tkinter thread.
    If the main thread is unresponsive for a defined timeout, it dumps stack traces 
    to a debug log file.
    """
    def __init__(self, root, timeout=5.0, check_interval=1.0):
        super().__init__(daemon=True)
        self.root = root
        self.timeout = timeout
        self.check_interval = check_interval
        self._hb_lock = threading.Lock()
        self.last_heartbeat = time.monotonic()
        self.stop_event = threading.Event()
        self.freeze_count = 0
        self._after_id = None
        self.log_file = os.path.join(os.path.dirname(os.path.dirname(__file__)), "Logs", "freeze_debug.txt")
        self._schedule_heartbeat()

    def _schedule_heartbeat(self):
        try:
            interval_ms = max(100, int(self.check_interval * 1000))
            self._after_id = self.root.after(interval_ms, self._heartbeat_tick)
        except Exception:
            self._after_id = None

    def _heartbeat_tick(self):
        if self.stop_event.is_set():
            return
        self._update_heartbeat()
        self._schedule_heartbeat()

    def run(self):
        print(f"[WATCHDOG] UI Watchdog active (Timeout: {self.timeout}s).")
        while not self.stop_event.wait(self.check_interval):
            with self._hb_lock:
                last_hb = self.last_heartbeat
            elapsed = time.monotonic() - last_hb
            if elapsed > self.timeout:
                self.freeze_count += 1
                self._report_freeze(elapsed)
                # Avoid spamming multiple reports for the same long freeze
                if self.stop_event.wait(self.timeout):
                    break

    def _update_heartbeat(self):
        """Called by the main thread to prove it is still alive and processing events."""
        with self._hb_lock:
            self.last_heartbeat = time.monotonic()

    def _report_freeze(self, duration):
        """Dumps current stack traces for all threads to help identify the block."""
        try:
            timestamp = time.strftime('%Y-%m-%d %H:%M:%S')
            msg = f"\n!!! UI FREEZE DETECTED !!! Duration: {duration:.2f}s | Timestamp: {timestamp}\n"
            print(msg, file=sys.__stderr__) # Print to real stderr, not the redirected one
            
            os.makedirs(os.path.dirname(self.log_file), exist_ok=True)
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(f"\n{'='*80}\n")
                f.write(f"FREEZE DETECTED AT: {timestamp}\n")
                f.write(f"Measured Duration: {duration:.2f}s\n")
                f.write(f"Freeze Event Count: {self.freeze_count}\n")
                f.write(f"{'='*80}\n\n")
                
                f.write("--- RESOURCE SNAPSHOT (starvation vs deadlock triage) ---\n")
                try:
                    import psutil
                    proc = psutil.Process()
                    proc.cpu_percent(interval=None)
                    time.sleep(0.25)
                    cpu_pct = proc.cpu_percent(interval=None)
                    rss_mib = proc.memory_info().rss / (1024 * 1024)
                    n_threads = proc.num_threads()
                    f.write(f"Process CPU: {cpu_pct:.1f}% | RSS: {rss_mib:.0f} MiB | Threads: {n_threads}\n")
                    gen_workers = []
                    for t in threading.enumerate():
                        tgt = getattr(t, "_target", None)
                        tname = getattr(tgt, "__name__", "") or ""
                        if "generation" in tname or "inference" in tname:
                            gen_workers.append(f"{t.name}({tname})")
                    f.write(f"Active generation/inference workers: {len(gen_workers)}"
                            + (f" -> {', '.join(gen_workers)}" if gen_workers else "") + "\n")
                    f.write("NOTE: High CPU + frozen UI = resource starvation (not a deadlock). "
                            "Idle CPU + frozen UI = true block. Concurrent generation workers = "
                            "serialization failure (should be impossible after inference-lock fix).\n")
                except Exception as diag_err:
                    f.write(f"[Resource snapshot unavailable: {diag_err}]\n")
                f.write("\n--- THREAD STACK DUMP ---\n")
                # sys._current_frames() returns a mapping of thread IDs to stack frames
                for thread_id, frame in sys._current_frames().items():
                    f.write(f"\nThread ID: {thread_id}")
                    if thread_id == threading.main_thread().ident:
                        f.write(" [MAIN THREAD - LIKELY BLOCKED]")
                    f.write("\n")
                    f.write("".join(traceback.format_stack(frame)))
                    f.write("-" * 40 + "\n")
                
                f.write("\n--- END OF DUMP ---\n")
                f.flush()
        except Exception as e:
            print(f"[WATCHDOG] Failed to generate freeze report: {e}", file=sys.__stderr__)

    def stop(self):
        """Gracefully stops the watchdog."""
        self.stop_event.set()
