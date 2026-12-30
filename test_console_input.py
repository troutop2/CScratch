import queue
import subprocess
import sys
import threading
import unittest
from types import SimpleNamespace
from blockcpp import Editor


class ConsoleInputTests(unittest.TestCase):
    def test_program_waits_for_live_input(self):
        state = SimpleNamespace(events=queue.Queue(), input_lock=threading.Lock(),
                                input_proc=None, proc=None, cancel=threading.Event())
        code = 'import sys; sys.stdout.write("Name? "); sys.stdout.flush(); print("Hello " + input() + "!")'
        worker = threading.Thread(target=Editor.execute_command,
            args=(state, [sys.executable, "-c", code], ".", None, None, True), daemon=True)
        worker.start()
        try:
            event = state.events.get(timeout=5)
            self.assertEqual(event[0], "input_ready")
            self.assertIsNone(state.input_proc.poll())
            prompt = state.events.get(timeout=5)
            self.assertEqual(prompt, ("log", "Name? "))
            with state.input_lock:
                state.input_proc.stdin.write("user\n")
                state.input_proc.stdin.flush()
            worker.join(timeout=5)
            self.assertFalse(worker.is_alive())
            logs = []
            while not state.events.empty():
                kind, data = state.events.get_nowait()
                if kind == "log": logs.append(data)
            self.assertIn("Hello user!", "".join(logs))
        finally:
            if state.proc and state.proc.poll() is None: state.proc.terminate()
            worker.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
