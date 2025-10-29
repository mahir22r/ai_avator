# test_controller.py
import queue
import time
import threading
import numpy as np
import os

# Ensure the main script can be imported
try:
    from controller import RenderController
except ImportError:
    print("Error: Could not import RenderController from main.py.")
    print("Please ensure this test script is in the same directory as main.py")
    exit()

class DataFeeder(threading.Thread):
    """
    A thread that simulates a real-time TTS stream by feeding mock audio
    and viseme data into the queues at a controlled pace.
    """
    def __init__(self, audio_queue, viseme_queue):
        super().__init__(daemon=True, name="DataFeederThread")
        self.audio_queue = audio_queue
        self.viseme_queue = viseme_queue
        self.viseme_events = []
        self.audio_chunks = []
        self._generate_mock_data()

    def _generate_mock_data(self):
        """
        Generates a sequence of visemes and a corresponding silent audio stream
        for the phrase "Hello world, this is a test."
        """
        print("Feeder: Generating mock data...")
        # (viseme_id, duration_in_ms)
        # Manually crafted for "Hello world, this is a test"
        viseme_sequence_with_durations = [
            (0, 100), # Silence
            (6, 75),  # H (in He-llo) -> CH
            (11, 120),# e
            (8, 60),  # l
            (13, 150),# o
            (0, 150), # Silence (space)
            (14, 80), # w (in wo-rld) -> U
            (9, 100), # r
            (8, 60),  # l
            (4, 90),  # d
            (0, 200), # Silence (comma)
            (3, 80),  # th (in thi-s) -> TH
            (12, 100),# i
            (7, 110), # s
            (0, 100), # Silence (space)
            (12, 60), # i (in i-s)
            (7, 130), # s
            (0, 100), # Silence (space)
            (15, 50), # a (schwa) -> E
            (0, 100), # Silence (space)
            (5, 90),  # t (in te-st) -> kk
            (11, 120),# e
            (7, 100), # s
            (5, 120), # t -> kk
            (0, 500)  # Trailing silence
        ]

        # 1. Create timestamped viseme events
        current_offset_ms = 0
        total_duration_ms = 0
        for viseme_id, duration_ms in viseme_sequence_with_durations:
            self.viseme_events.append({
                'signal': 'stream',
                'viseme_id': viseme_id,
                'audio_offset_ms': current_offset_ms
            })
            current_offset_ms += duration_ms
        total_duration_ms = current_offset_ms

        # 2. Generate silent audio stream of the same total duration
        sample_rate = 16000  # 16kHz
        bytes_per_sample = 2 # paInt16
        total_duration_sec = total_duration_ms / 1000
        num_samples = int(sample_rate * total_duration_sec)
        audio_data = np.zeros(num_samples, dtype=np.int16).tobytes()

        # 3. Chunk the audio data into 100ms pieces
        chunk_duration_ms = 100
        chunk_size_bytes = int(sample_rate * (chunk_duration_ms / 1000) * bytes_per_sample)
        
        self.audio_chunks = [
            audio_data[i:i + chunk_size_bytes] 
            for i in range(0, len(audio_data), chunk_size_bytes)
        ]
        print(f"Feeder: Generated {len(self.viseme_events)} visemes and {len(self.audio_chunks)} audio chunks.")
        print(f"Feeder: Total animation duration: {total_duration_sec:.2f} seconds.")


    def run(self):
        """
        The main loop for the feeder thread.
        """
        print("Feeder: Starting data stream.")
        
        # Signal the start of a new audio stream
        self.audio_queue.put({'signal': 'start'})
        self.viseme_queue.put({'signal': 'start'})
        
        # Wait a moment for the controller to initialize its master clock
        time.sleep(0.1)

        # Feed data in real-time
        chunk_duration_sec = 0.1 # Each chunk is 100ms
        for i, chunk in enumerate(self.audio_chunks):
            # In a real scenario, visemes would arrive just before or with the audio
            # Here, we pre-send all visemes and let the controller's clock handle timing.
            # A more complex simulation could trickle-feed them based on timestamps.
            if i == 0:
                for event in self.viseme_events:
                    self.viseme_queue.put(event)
                print("Feeder: All viseme events have been queued.")
            
            self.audio_queue.put({'signal': 'stream', 'data': chunk})
            print(f"  > Fed audio chunk {i+1}/{len(self.audio_chunks)}")
            time.sleep(chunk_duration_sec) # Wait for the chunk duration to simulate live stream

        # Signal the end of the stream
        self.audio_queue.put({'signal': 'end'})
        self.viseme_queue.put({'signal': 'end'})
        print("Feeder: End of stream signal sent. Feeder thread finished.")


def run_test():
    """
    Main function to set up and run the test.
    """
    # Check for Blender executable path in .env
    if not os.getenv("BLENDER_EXECUTABLE_PATH"):
        print("ERROR: BLENDER_EXECUTABLE_PATH not set in your .env file.")
        print("Please create a .env file and add the path to your Blender executable.")
        return

    time.sleep(3)
    audio_q = queue.Queue()
    viseme_q = queue.Queue()

    # 1. Initialize and start the RenderController
    print("Main: Initializing RenderController...")
    controller = RenderController(audio_queue=audio_q, viseme_queue=viseme_q)

    controller.start()
    
    # 2. Start up Blender and wait for connection
    print("Main: Waiting for Blender connection to be established by the controller...")
    is_connected = controller.is_ready.wait(timeout=30) # Wait up to 30 seconds

    if not is_connected:
        print("Main: Timed out waiting for Blender connection. Aborting test.")
        controller.stopsignal()
        controller.join()
        return
    
    print("Main: Blender connection successful. Starting data feeder.")

    # 3. Initialize and start the DataFeeder
    feeder = DataFeeder(audio_queue=audio_q, viseme_queue=viseme_q)
    feeder.start()

    # 4. Wait for the feeder to finish sending all its data
    feeder.join()

    # 5. Wait a bit longer for the last audio chunk to finish "playing"
    print("Main: Feeder finished. Giving controller 2 seconds to finish playback...")
    time.sleep(2)

    # 6. Cleanly shut down the controller and Blender
    print("Main: Sending stop signal to controller...")
    controller.stopsignal()
    controller.join() # Wait for the controller thread to terminate

    print("\n--- Test script finished cleanly. ---")
    print("Check the Blender window for smooth viseme animation during the test.")

if __name__ == "__main__":
    run_test()