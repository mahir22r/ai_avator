# debug_callbacks.py
import azure.cognitiveservices.speech as speechsdk
import os
import threading
import time
from dotenv import load_dotenv

load_dotenv()

# An event to signal when the synthesis process is fully complete
synthesis_finished_event = threading.Event()

# --- Simple Callback Functions (No classes involved) ---

def on_synthesis_started(evt):
    """Callback for the synthesis started event."""
    print(f"\n✅✅✅ STARTED event fired: SessionId({evt.session_id})\n")

def on_synthesizing(evt):
    """Callback for receiving audio chunks."""
    print(f"   -> Synthesizing chunk: {len(evt.result.audio_data)} bytes")

def on_viseme_received(evt):
    """Callback for receiving viseme data."""
    print(f"   -> Viseme received: ID({evt.viseme_id}) Offset({evt.audio_offset / 10000}ms)")

def on_synthesis_completed(evt):
    """Callback for the synthesis completed event."""
    print(f"\n✅✅✅ COMPLETED event fired: SessionId({evt.session_id})")
    print(f"   -> Total audio data size in result object: {len(evt.result.audio_data)} bytes")
    synthesis_finished_event.set()  # Signal to the main thread that we are done

def on_synthesis_canceled(evt):
    """Callback for a canceled synthesis."""
    cancellation = evt.result.cancellation_details
    print(f"\n🔥🔥🔥 CANCELED event fired: Reason({cancellation.reason})")
    if cancellation.reason == speechsdk.CancellationReason.Error:
        print(f"   -> Error details: {cancellation.error_details}")
    synthesis_finished_event.set() # Also signal completion on failure

def synthesis_worker_thread():
    """
    This function runs in a separate thread and performs the TTS.
    It mirrors the core logic of your ChatBot's run method.
    """
    print("--- Worker thread started. Initializing SDK. ---")
    try:
        speech_key = os.getenv("SPEECH_KEY")
        speech_endpoint = os.getenv("SPEECH_ENDPOINT")

        speech_config = speechsdk.SpeechConfig(subscription=speech_key, endpoint=speech_endpoint)
        
        # Use PullAudioOutputStream to match your non-blocking, in-memory stream setup
        pull_stream = speechsdk.audio.PullAudioOutputStream()
        audio_config = speechsdk.audio.AudioConfig(stream=pull_stream)

        synthesizer = speechsdk.SpeechSynthesizer(speech_config=speech_config, audio_config=audio_config)

        # Connect callbacks directly to the simple functions
        synthesizer.synthesis_started.connect(on_synthesis_started)
        synthesizer.synthesizing.connect(on_synthesizing)
        synthesizer.viseme_received.connect(on_viseme_received)
        synthesizer.synthesis_completed.connect(on_synthesis_completed)
        synthesizer.synthesis_canceled.connect(on_synthesis_canceled)

        print("--- SDK Initialized. Starting synthesis for 'Testing one two three.' ---")
        future = synthesizer.speak_text_async("Testing one two three.")
        
        # This checks for immediate errors after the call is made
        result = future.get()
        print(f"--- future.get() returned with reason: {result.reason} ---")

    except Exception as e:
        print(f"An error occurred in the worker thread: {e}")
        synthesis_finished_event.set() # Ensure the main thread doesn't hang on error

# --- Main execution block ---
if __name__ == "__main__":
    print("--- Main thread started. ---")
    
    worker = threading.Thread(target=synthesis_worker_thread)
    worker.start()

    print("--- Main thread is now waiting for the synthesis to finish... ---")
    finished_in_time = synthesis_finished_event.wait(timeout=15)

    if finished_in_time:
        print("--- Main thread confirmed synthesis finished. ---")
    else:
        print("--- Main thread TIMED OUT. The completed/canceled event never fired. ---")
    
    worker.join()
    print("--- Main thread exiting. ---")