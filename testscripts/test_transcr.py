import azure.cognitiveservices.speech as speechsdk
import time

# --- 1. Configuration ---
# Replace with your own subscription key and service region.
# It's recommended to use environment variables for security.
SPEECH_KEY = "3byNp0X3eX1lh7n4erh6cGZHSIdzQOx5kgxU9Zos5WZnAUVZFt9qJQQJ99BHAC5RqLJXJ3w3AAAYACOGhJK6"
SPEECH_REGION = "westeurope"
SPEECH_ENDPOINT = "https://demo-app-avatar-joi.cognitiveservices.azure.com/"

# Replace with the path to your WAV file.
# The audio file must be a single-channel (mono) WAV file with a sampling rate of 16kHz.
WAV_FILE_PATH = r"samples/sample1.wav"

# --- 2. Setup the Speech Recognizer ---
# This configures the connection to your Azure AI Speech resource.
speech_config = speechsdk.SpeechConfig(subscription=SPEECH_KEY, endpoint=SPEECH_ENDPOINT)

# This tells the service where to find the audio input.
# In this case, it's a local WAV file.
audio_config = speechsdk.audio.AudioConfig(filename=WAV_FILE_PATH)

# Creates a recognizer that will process the audio from the specified file.
speech_recognizer = speechsdk.SpeechRecognizer(speech_config=speech_config, audio_config=audio_config)

# --- 3. Perform the Recognition ---
print(f"Starting recognition from file: {WAV_FILE_PATH}")

# The `recognize_once_async` method sends the audio to the service for a single
# utterance recognition. `.get()` waits for the process to complete.
# For long audio files, consider using `start_continuous_recognition_async`.
result = speech_recognizer.recognize_once_async().get()

# --- 4. Check the Result ---
# This checks if the recognition was successful or if there was an error.
if result.reason == speechsdk.ResultReason.RecognizedSpeech:
    # If successful, print the transcribed text.
    print(f"\nRecognition successful!")
    print(f"Recognized text: {result.text}")
elif result.reason == speechsdk.ResultReason.NoMatch:
    # This occurs if the audio is silent or the service couldn't match it to any words.
    print(f"\nNo speech could be recognized from the audio.")
elif result.reason == speechsdk.ResultReason.Canceled:
    # This handles cases where the recognition is canceled, often due to an error.
    cancellation_details = result.cancellation_details
    print(f"\nSpeech Recognition canceled: {cancellation_details.reason}")
    if cancellation_details.reason == speechsdk.CancellationReason.Error:
        print(f"Error details: {cancellation_details.error_details}")
        print("Did you set the speech resource key and region values correctly?")

print("\n--- Recognition finished. ---")
