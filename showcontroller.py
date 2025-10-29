import threading
import queue
import pyaudio
import cv2
import numpy as np
import time

# --- Configuration ---
# These must match the settings in your controller and blender script
AUDIO_SAMPLE_RATE = 16000
AUDIO_CHANNELS = 1
RENDER_WIDTH = 1920
RENDER_HEIGHT = 1080

class TestPlayer(threading.Thread):
    """
    A threaded player that consumes audio and video queues to provide a real-time
    preview of the RenderController's output.
    """
    def __init__(self, audio_queue: queue.Queue, video_queue: queue.Queue):
        super().__init__(daemon=True, name="TestPlayer")
        self.audio_queue = audio_queue
        self.video_queue = video_queue
        self._stop_event = threading.Event()
        self.audio_thread = None
        self.video_thread = None

    def _audio_loop(self):
        """Consumes the audio queue and plays chunks through PyAudio."""
        print("[Player-Audio] Audio thread started.")
        p = pyaudio.PyAudio()
        stream = p.open(format=pyaudio.paInt16,
                        channels=AUDIO_CHANNELS,
                        rate=AUDIO_SAMPLE_RATE,
                        output=True)

        while not self._stop_event.is_set():
            try:
                item = self.audio_queue.get(timeout=0.5)
                stream.write(item['frame'])
            except queue.Empty:
                continue # This is normal when idle

        print("[Player-Audio] Audio thread shutting down.")
        stream.stop_stream()
        stream.close()
        p.terminate()

    def _video_loop(self):
        """Consumes the video queue and displays frames using OpenCV."""
        print("[Player-Video] Video thread started.")
        window_name = "Real-time Test Player"
        cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)
        
        # --- DIAGNOSTICS VARIABLES ---
        expected_bytes = RENDER_WIDTH * RENDER_HEIGHT * 4 # 4 channels for RGBA
        total_frames_received = 0
        valid_frames_processed = 0
        corrupt_frames_skipped = 0
        # A low standard deviation means all pixels are very similar (i.e., a blank frame)
        BLANK_FRAME_THRESHOLD = 1.0 

        while not self._stop_event.is_set():
            try:
                item = self.video_queue.get(timeout=0.5)
                total_frames_received += 1
                frame_data = item['frame']

                # 1. DIAGNOSTIC: Check if the frame data has the correct size
                if len(frame_data) != expected_bytes:
                    print(f"[Player-Video] WARNING: Corrupt frame received. Expected {expected_bytes} bytes, got {len(frame_data)}. Skipping.")
                    corrupt_frames_skipped += 1
                    continue

                # Convert raw RGBA bytes to a NumPy array
                np_frame = np.frombuffer(frame_data, dtype=np.uint8).reshape((RENDER_HEIGHT, RENDER_WIDTH, 4))
                
                # 2. DIAGNOSTIC: Check if the frame is blank (all one color)
                if np_frame.std() < BLANK_FRAME_THRESHOLD:
                    print(f"[Player-Video] WARNING: BLANK FRAME DETECTED (std: {np_frame.std():.2f}). Blender might not be rendering correctly.")

                # Convert RGBA from Blender to BGR for OpenCV
                bgr_frame = cv2.cvtColor(np_frame, cv2.COLOR_RGBA2BGR)

                cv2.imshow(window_name, bgr_frame)
                valid_frames_processed += 1
                
                # Print stats periodically
                if total_frames_received % 120 == 0:
                    print(f"[Player-Video] Stats: Received={total_frames_received}, Processed={valid_frames_processed}, Corrupt={corrupt_frames_skipped}")

                if cv2.waitKey(1) & 0xFF == ord('q'):
                    self._stop_event.set()
                    break
            except queue.Empty:
                continue # Normal when idle
            except Exception as e:
                corrupt_frames_skipped += 1
                print(f"[Player-Video] ERROR processing frame: {e}. Skipping.")

        # --- FINAL DIAGNOSTIC REPORT ---
        print("[Player-Video] Video thread shutting down.")
        print("---" * 10)
        print("Final Video Playback Report:")
        print(f"  - Total Frames Received: {total_frames_received}")
        print(f"  - Valid Frames Processed: {valid_frames_processed}")
        print(f"  - Corrupt/Skipped Frames: {corrupt_frames_skipped}")
        print("---" * 10)
        cv2.destroyAllWindows()

    def run(self):
        """Starts the audio and video consumer threads."""
        print("[Player] Starting consumer threads...")
        self.audio_thread = threading.Thread(target=self._audio_loop, daemon=True)
        self.video_thread = threading.Thread(target=self._video_loop, daemon=True)
        
        self.audio_thread.start()
        self.video_thread.start()
        
        self._stop_event.wait()
        
        self.audio_thread.join()
        self.video_thread.join()
        print("[Player] All consumer threads have finished.")

    def stop(self):
        """Signals the player and its sub-threads to stop."""
        print("[Player] Stop signal received.")
        self._stop_event.set()

if __name__ == '__main__':
    # --- This block now runs the full application pipeline ---
    import AI
    import controller
    import time
    import threading

    bot = AI.ChatBot()

    renderController = controller.RenderController(
        input_audio_queue=bot.audio_queue, 
        input_viseme_queue=bot.viseme_queue
    )

    try:
        renderController.start()
        if not renderController.is_ready.wait(timeout=30):
            raise RuntimeError("Timed out waiting for RenderController to be ready.")

        bot.start()
        if not bot.is_ready.wait(timeout=30):
            raise RuntimeError("Timed out waiting for ChatBot to be ready.")
        
        player = TestPlayer(
            audio_queue=renderController.output_audio_queue, 
            video_queue=renderController.output_video_queue
        )
        player.start()

        output_file = "samples/sample3.wav"
        bot.audio_prompt(filename=output_file)
        print("Prompt 1 sent. Waiting for completion...")
        time.sleep(25)

        output_file = "samples/sample2.wav"
        bot.audio_prompt(filename=output_file)
        print("Prompt 2 sent. Waiting for completion...")
        time.sleep(25)

        output_file = "samples/sample4.wav"
        bot.audio_prompt(filename=output_file)
        print("Prompt 3 sent. Waiting for completion...")
        time.sleep(25)

    finally:
        print("Shutdown sequence initiated.")
        bot.close()
        renderController.stopsignal()
        player.stop()
        
        renderController.join()
        player.join()
        print("Shutdown complete.")
