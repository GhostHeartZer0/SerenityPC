 def check_process_queue(self):
        """Asynchronous heartbeat loop. Processes worker messages and updates UI."""
        try:
            while True:
                msg = self.process_queue.get_nowait()
                status = msg.get("status")
                handler = self.queue_handlers.get(status)
                if handler: 
                    handler(msg)
                else:
                    print(f"Warning: No handler for queue status '{status}'")
                self.process_queue.task_done()
        except queue.Empty:
            pass
        except Exception as e:
            print(f"Error in check_process_queue: {e}\n{traceback.format_exc()}")
        finally:
            self.root.after(100, self.check_process_queue)

    # ================= ANIMATION ENGINE =================
    def _lerp_color(self, c1, c2, t):
        try:
            r1, g1, b1 = self.root.winfo_rgb(c1)
            r2, g2, b2 = self.root.winfo_rgb(c2)
            r = int(r1 + (r2 - r1) * t) // 256
            g = int(g1 + (g2 - g1) * t) // 256
            b = int(b1 + (b2 - b1) * t) // 256
            return f"#{r:02x}{g:02x}{b:02x}"
        except: return c2