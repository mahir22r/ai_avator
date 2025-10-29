from openai import AzureOpenAI
import azure.cognitiveservices.speech as speechsdk
import httpx
from audio import record
import queue
import os
from dotenv import load_dotenv
import threading
import time
import uuid
load_dotenv()

"""
threaded wrapper for genAIhub and azure cognitive speech services. aggregates services by taking user audio and converts to avatar visemes and audio in realtime  

possible signals in audio and viseme queue:
start: indicates start of a new synthesis
end: indicates end of a synthesis
stream: synthesis is currently streaming
close: signals close of the controller process
exec: execute a function (only in internal task queue)

example usage:
--- 1. Initialize and Start the Bot ---
bot = ChatBot()
bot.start()

--- 2. Record Audio and Call audio_prompt ---
output_file = "audios/prompt.wav"

--- This call returns immediately, and the bot works in the background
bot.audio_prompt(filename=output_file)

# --- 3. Wait and then Cleanly Shut Down ---
time.sleep(20) # Adjust duration as needed

bot.close()

"""
class ChatBot(threading.Thread):
    def __init__(self, 
                 name: str = "Joi",
                 role: str = "A helpful and friendly AI assistant.",
                 tone: str = "Be very concise. Maintain a fun, polite and professional tone. Don't use emojis.",
                 stream: bool = True,
                 speech_output: str = "audios/Joi.wav"):
        
        super().__init__(daemon=True, name="chatBotThread")
        self.task_queue = queue.Queue()

        self.API_KEY = os.getenv("API_KEY")
        
        self.LLM_MODEL_NAME = os.getenv("LLM_MODEL_NAME")
        self.LLM_ENDPOINT = os.getenv("LLM_ENDPOINT")
        
        self.STT_MODEL_NAME = os.getenv("STT_MODEL_NAME")
        self.STT_ENDPOINT = os.getenv("STT_ENDPOINT")

        self.SPEECH_KEY = os.getenv("SPEECH_KEY")
        self.SPEECH_ENDPOINT = os.getenv("SPEECH_ENDPOINT")

        self.stream = stream
        self.is_ready = threading.Event()
        self.in_progress = threading.Event()

    
        #create genAIHub LLM client
        try:
            http_client = httpx.Client(verify=False)
            self.LLM_client = AzureOpenAI(api_key=self.API_KEY,
                                          api_version='2024-10-21',
                                          azure_endpoint=self.LLM_ENDPOINT,
                                          http_client=http_client)
        except Exception as e:
            print(f"[CLIENT] ERROR: error creating LLM client: {e}")
            self.LLM_client = None
        
        # #genAIHub audio inference client (run for user voice transcription through genAIHub)
        # try:
        #     http_client = httpx.Client(verify=False)
        #     self.STT_client = AzureOpenAI(api_key=self.API_KEY,
        #                                   api_version='2024-10-21',
        #                                   azure_endpoint=self.STT_ENDPOINT,
        #                                   http_client=http_client)
        # except Exception as e:
        #     #print(f"Error creating whisper client: {e}")
        #     self.STT_client = None

        
        # #Speech synthesizer (client) DEFERRED TO A SEPERATE FUNCTION DUE TO THREAD ISSUES
        # try:
        #     if self.stream:
        #         pull_stream = speechsdk.audio.PullAudioOutputStream()
        #         audio_config = speechsdk.audio.AudioConfig(stream=pull_stream)
        #     else:
        #         audio_config = speechsdk.audio.AudioOutputConfig(filename=speech_output)
        #     self.speech_config = speechsdk.SpeechConfig(subscription=self.SPEECH_KEY, endpoint=self.SPEECH_ENDPOINT)
        #     self.synthesizer = speechsdk.SpeechSynthesizer(speech_config=self.speech_config, audio_config=audio_config)
        # except Exception as e:
        #     #print(f"Error creating speech client: {e}")
        #     self.speech_config = None
        #     self.speech_synthesizer = None
        
        # #connect callback functions to synthesizer
        # self.synthesizer.synthesis_started.connect(lambda evt: self.on_synthesis_started(evt))
        # self.synthesizer.viseme_received.connect(lambda evt: self.on_viseme_received(evt))
        # self.synthesizer.synthesis_completed.connect(lambda evt: self.on_synthesis_ended(evt))

        # if self.stream:
        #     self.synthesizer.synthesizing.connect(lambda evt: self.on_audio_chunk_received(evt))
        #     self.viseme_queue = queue.Queue()
        #     self.audio_queue = queue.Queue()
        # else:
        #     self.viseme_data = []
        
        # self.synthesis_complete_event = threading.Event()

        self.speech_config = None
        self.synthesizer = None
        self.viseme_queue = queue.Queue()
        self.audio_queue = queue.Queue()
        
        #give initial contexts and prompts.
        system_message = f"You are {role}. Your name is {name}. {tone}"
        self.conversation = [{"role": "system", "content": system_message}]

        # Internal: track active stream id to tag start/end reliably
        self._active_stream_id = None
    

    def _initialize_speech_objects(self):
        """
        Initializes all Azure Speech SDK objects from within the thread.
        This solves the thread affinity and stream blocking issues.
        """
        #print("Initializing Azure Speech SDK objects in worker thread...")
        try:
            self.speech_config = speechsdk.SpeechConfig(subscription=self.SPEECH_KEY, endpoint=self.SPEECH_ENDPOINT)

            # Use a non-blocking PullAudioOutputStream. This allows you to get
            # audio chunks in a queue without playing to speakers and without
            # blocking the thread, which lets callbacks fire correctly.
            pull_stream = speechsdk.audio.PullAudioOutputStream()
            audio_config = speechsdk.audio.AudioConfig(stream=pull_stream)

            self.synthesizer = speechsdk.SpeechSynthesizer(speech_config=self.speech_config, audio_config=audio_config)


            self.synthesizer.synthesis_started.connect(self.on_synthesis_started)
            self.synthesizer.viseme_received.connect(self.on_viseme_received)
            self.synthesizer.synthesis_completed.connect(self.on_synthesis_ended)
            self.synthesizer.synthesizing.connect(self.on_audio_chunk_received)

            #print("SDK objects initialized successfully.")
        except Exception as e:
            print(f"[CLIENT] ERROR: Error initializing Speech SDK: {e}")
            pass
    
    #main running thread. holds the thread.
    def run(self):
        """
        The main loop for this worker thread. It waits for requests and processes them.
        """
        #speech sdk objects are initialised here due to thread affinity.
        self._initialize_speech_objects()
        self.is_ready.set()
        while True:
            task = self.task_queue.get()
            if task is None:
                continue
            elif task['signal']=="close": # Shutdown signal
                print("stopped client thread")
                return
            elif task['function']=="audio_prompt":
                data = task['data']
                self._audio_prompt(data['filename'], data['temperature'], data['max_tokens'])
    
    def close(self):
        """close the worker thread."""
        self.task_queue.put({'signal': 'close'})
        self.join()

    #prompt functionalities
    def text_prompt(self, 
                  prompt: str,
                  temperature: float = 0.7,
                  max_tokens: int = 500,
                  audio_response: bool=False
                  ):
        """LLM response for a given prompt"""
        try:
            response = self.LLM_client.chat.completions.create(
                model=self.LLM_MODEL_NAME,
                messages=(self.conversation + [{"role": "user", "content": prompt}]),
                max_tokens=max_tokens,
                temperature=temperature,
                stream=False
            )
        except Exception as e:
            print(f"[CLIENT] ERROR: error during LLM response: {e}")
            return "I apologize, but I encountered an error while generating a response. Please try again later."
        
        reply = response.choices[0].message.content
        self.conversation.append({"role": "user", "content": prompt})
        self.conversation.append({"role": "assistant", "content": reply})
        return reply
    
    def audio_prompt(self,
                          filename: str='audios/user.wav',
                          temperature: float = 0.7,
                          max_tokens: int = 500,
                          audio_response: bool =True):
        """
        transcripts user voice using STT models and generates LLM response. when called runs in worker thread. 
        Note: no option for text response.
        """
        self.task_queue.put({'signal': 'exec', 
                             'function': 'audio_prompt', 
                             'data': {'filename': filename, 'temperature': temperature, 'max_tokens': max_tokens}})
        self.in_progress.set()

    

    def _audio_prompt(self,
                          filename: str='audios/user.wav',
                          temperature: float = 0.7,
                          max_tokens: int = 500,
                          audio_response: bool =True):
        """transcripts user voice using STT models and generates LLM response. when called runs in calling thread."""
    
        # # for going through genai hub:
        # try:
        #     transcription = self.STT_client.audio.transcriptions.create(
        #         file=open(filename, "rb"),          
        #         model=self.STT_MODEL_NAME
        #         )
        # except Exception as e:
        #     print(f"[CLIENT] ERROR: error in transcription: {e}")
        #     return '', ''

        #for going through cognitive speech services:
        try:
            audio_config = speechsdk.audio.AudioConfig(filename=filename)
            speech_recognizer = speechsdk.SpeechRecognizer(speech_config=self.speech_config, audio_config=audio_config)
            transcription = speech_recognizer.recognize_once_async().get()
        except Exception as e:
            print(f"[CLIENT] ERROR: error in transcription: {e}")
            # Ensure transcription object exists for the next block
            transcription = None

        transcript_text = ""
        if transcription and transcription.reason == speechsdk.ResultReason.RecognizedSpeech:
            print(f"[CLIENT] transcripted text: {transcription.text}")
            transcript_text = transcription.text
        elif transcription and transcription.reason == speechsdk.ResultReason.NoMatch:
            # This occurs if the audio is silent or the service couldn't match it to any words.
            transcript_text = ""
        else:
            # Handle cases where transcription might have failed
            print("[CLIENT] Speech could not be recognized.")
            transcript_text = ""

        if not transcript_text:
            print("[CLIENT] Aborting prompt due to no recognized speech or error.")
            self.in_progress.clear()
            return "", ""

        if not audio_response:
            return self.text_prompt(transcript_text, temperature=temperature, max_tokens=max_tokens), transcript_text
        else:
            text_response = self.text_prompt(transcript_text, temperature=temperature, max_tokens=max_tokens)
            self.generate_audio_response(text=text_response)
    
    #response functionalities
    def generate_audio_response(self, text: str):
        """
        Uses azure speech services to generate speech in realtime.
        """
        #print(f"[CLIENT] Using pre-initialized synthesizer to speak: '{text}'")
        
        try:
            # Use a unique id to tag this synthesis session (some SDK events don't expose stream_id)
            self._active_stream_id = str(uuid.uuid4())

            # Use the class's synthesizer object (non-blocking)
            self.synthesizer.speak_text_async(text)

            # --- DO NOT BLOCK --- 
            # Do NOT call .get() or .get_async() here.
            # Let the SDK push events into your callback functions in real time.

        except Exception as e:
            print(f"[CLIENT] ERROR: error during speech synthesis: {e}")
            pass

    def _resolve_stream_id(self, evt):
        """Best-effort stream id extraction compatible with all event types."""
        sid = None
        try:
            # Some events have evt.result.stream_id
            sid = getattr(getattr(evt, 'result', None), 'stream_id', None)
        except Exception:
            sid = None
        if not sid:
            # Fall back to the active id we tagged when we started speaking
            sid = self._active_stream_id
        # Final fallback to a constant string to avoid exceptions inside SDK threads
        return sid or 'unknown'

    def on_synthesis_started(self, evt):
        """
        Callback function that is executed when the synthesis has just started.
        """
        try:
            #stream_id = self._resolve_stream_id(evt)
            stream_id = None
            print(f"\nSynthesis started for stream ID: {stream_id}")
            if self.stream:
                self.viseme_queue.put({'signal': 'start', 'stream_id': stream_id})
                self.audio_queue.put({'signal': 'start', 'stream_id': stream_id})
        except Exception as _:
            # Never allow exceptions to escape SDK callback threads
            pass
    
    def on_synthesis_ended(self, evt):
        """
        Callback function that is executed when the synthesis has just started.
        """
        try:
            stream_id = self._resolve_stream_id(evt)
            #print(f"\nSynthesis ended for stream ID: {stream_id}")
            if self.stream:
                self.viseme_queue.put({'signal': 'end', 'stream_id': stream_id})
                self.audio_queue.put({'signal': 'end', 'stream_id': stream_id})
        except Exception as _:
            # Never allow exceptions to escape SDK callback threads
            pass
        self.in_progress.clear()
        

    def on_viseme_received(self, evt):
        """
        Callback function that collects viseme information.
        """
        try:
            #print(f"[CLIENT] Viseme received: Viseme ID={evt.viseme_id}, Audio offset={(evt.audio_offset / 10000)}ms")
            if self.stream:
                self.viseme_queue.put({
                    'signal': 'stream',
                    'viseme_id': evt.viseme_id,
                    'audio_offset_ms': (evt.audio_offset / 10000)
                })
            else:
                self.viseme_data.append({
                    'viseme_id': evt.viseme_id,
                    'audio_offset_ms': (evt.audio_offset / 10000)
                })
        except Exception as _:
            pass
    
    def on_audio_chunk_received(self, evt):
        """
        Callback for the 'synthesizing' event. Puts audio chunks in the queue.
        """
        try:
            #print(f"[CLIENT] audio recieved: {len(evt.result.audio_data)} bytes received")
            if self.stream:
                self.audio_queue.put({'signal': 'stream', 'data': evt.result.audio_data})
        except Exception as _:
            pass


# bot.generate_audio_response("Hello, my name is Joi")
# #print("\n--- Verification Metrics ---")
# #print(f"Audio chunks recieved: {bot.audio_queue.qsize()}")
# #print(f"single chunk size: {sys.getsizeof(bot.audio_queue.get())}")
# #print(f"Audio Queue Size: {sys.getsizeof(bot.audio_queue)} bytes")
# #print(f"Viseme Queue Size (Events Received): {bot.viseme_queue.qsize()}")
# #print("----------------------------")

if __name__=="__main__":
    #demonstration. uncomment print statements in on_viseme_received, on_audio_recieved
    bot = ChatBot()
    bot.start()

    output_file = "samples/sample1.wav"

    bot.audio_prompt(filename=output_file)

    # --- 3. Wait and then Cleanly Shut Down ---
    time.sleep(10) # Adjust duration as needed

    bot.close()
