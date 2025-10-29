import os
import numpy as np
import sounddevice as sd
from scipy.io.wavfile import write
from pynput import keyboard

def record(filename="audios/user.wav", sample_rate=16000, channels=1):
    """
    Records audio while spacebar is held down.
    Saves to the given filename after releasing the spacebar.
    
    Args:
        filename (str): Path to save the .wav file.
        sample_rate (int): Audio sample rate.
        channels (int): Number of audio channels (1=mono, 2=stereo).
    """
    audio_frames = []
    is_recording = [False]  # Using list for mutability inside callbacks

    def clear_existing_file():
        if os.path.exists(filename):
            try:
                os.remove(filename)
                print(f"[INFO] Existing file '{filename}' cleared.")
            except Exception as e:
                print(f"[ERROR] Could not delete existing file: {e}")
                raise

    def audio_callback(indata, frames, time, status):
        if is_recording[0]:
            audio_frames.append(indata.copy())

    def on_press(key):
        if key == keyboard.Key.space and not is_recording[0]:
            is_recording[0] = True
            # print("[INFO] Recording started. Hold SPACE to continue recording...")
            stream.start()

    def on_release(key):
        if key == keyboard.Key.space:
            is_recording[0] = False
            # print("[INFO] Recording stopped.")
            stream.stop()
            save_audio()
            #print(f"[INFO] Audio saved to '{filename}'. Exiting listener.")
            return False  # Stop listener

    def save_audio():
        if not audio_frames:
            print("[WARNING] No audio recorded.")
            return
        audio_data = np.concatenate(audio_frames, axis=0)
        audio_data = np.int16(audio_data * 32767)
        write(filename, sample_rate, audio_data)

    #clear_existing_file()

    try:
        stream = sd.InputStream(
            samplerate=sample_rate,
            channels=channels,
            callback=audio_callback,
            dtype='float32'
        )

        #print("Press and hold the SPACEBAR to record. Release to stop and save.")
        with keyboard.Listener(on_press=on_press, on_release=on_release) as listener:
            listener.join()

    except Exception as e:
        print(f"[FATAL] {e}")
        raise

if __name__=="__main__":
    record()