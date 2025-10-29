from openai import AzureOpenAI
import azure.cognitiveservices.speech as speechsdk
import httpx
from audio import record
import queue
import os
from dotenv import load_dotenv

load_dotenv()

"""
possible signals in audio and viseme queue:
start: indicates start of a new synthesis
end: indicates end of a synthesis
stream: synthesis is currently streaming
close: signals close of the controller process
"""
class chatBot:
    def __init__(self, 
                 name: str = "Joi",
                 role: str = "A helpful and friendly AI assistant.",
                 tone: str = "Be concise. Maintain a fun, polite and professional tone. Don't use emojis.",
                 stream: bool = True,
                 speech_output: str = "audios/Joi.wav"):
        
        self.API_KEY = os.getenv("API_KEY")
        
        self.LLM_MODEL_NAME = os.getenv("LLM_MODEL_NAME")
        self.LLM_ENDPOINT = os.getenv("LLM_ENDPOINT")
        
        self.STT_MODEL_NAME = os.getenv("STT_MODEL_NAME")
        self.STT_ENDPOINT = os.getenv("STT_ENDPOINT")

        self.SPEECH_KEY = os.getenv("SPEECH_KEY")
        self.SPEECH_ENDPOINT = os.getenv("SPEECH_ENDPOINT")
    
        #create genAIHub LLM client
        try:
            http_client = httpx.Client(verify=False)
            self.LLM_client = AzureOpenAI(api_key=self.API_KEY,
                                api_version='2024-10-21',
                                azure_endpoint=self.LLM_ENDPOINT,
                                http_client=http_client)
        except Exception as e:
            print(f"Error creating LLM client: {e}")
            self.LLM_client = None
        
        # #genAIHub audio inference client
        # try:
        #     http_client = httpx.Client(verify=False)
        #     self.STT_client = AzureOpenAI(api_key=self.API_KEY,
        #                         api_version='2024-10-21',
        #                         azure_endpoint=self.STT_ENDPOINT,
        #                         http_client=http_client)
        # except Exception as e:
        #     print(f"Error creating whisper client: {e}")
        #     self.STT_client = None

        
        #Speech synthesizer (client)
        try:
            if self.stream:
                pull_stream = speechsdk.audio.PullAudioOutputStream()
                audio_config = speechsdk.audio.AudioConfig(stream=pull_stream)
            else:
                audio_config = speechsdk.audio.AudioOutputConfig(filename=speech_output)
            self.speech_config = speechsdk.SpeechConfig(subscription=self.SPEECH_KEY, endpoint=self.SPEECH_ENDPOINT)
            self.synthesizer = speechsdk.SpeechSynthesizer(speech_config=self.speech_config, audio_config=audio_config)
        except Exception as e:
            print(f"Error creating speech client: {e}")
            self.speech_config = None
            self.speech_synthesizer = None
        
        #connect callback functions to synthesizer
        self.synthesizer.synthesis_started.connect(self.on_synthesis_started)
        self.synthesizer.viseme_received.connect(self.on_viseme_received)
        self.synthesizer.synthesis_completed.connect(self.on_synthesis_ended)

        self.stream = stream
        if self.stream:
            self.synthesizer.synthesizing.connect(self.on_audio_chunk_received)
            self.viseme_queue = queue.Queue()
            self.audio_queue = queue.Queue()
        else:
            self.viseme_data = []
        
        #give initial contexts and prompts.
        system_message = f"You are {role}. Your name is {name}. {tone}"
        self.conversation = [{"role": "system", "content": system_message}]
    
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
            print(f"An error occurred during AI response generation: {e}")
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
        """transcripts user voice using STT models and generates LLM response"""
        
        # # for going through genai hub:
        # try:
        #     transcription = self.STT_client.audio.transcriptions.create(
        #         file=open(filename, "rb"),          
        #         model=self.STT_MODEL_NAME
        #         )
        # except Exception as e:
        #     print(f"error in transcription: {e}")
        #     return '', ''

        #for going through cognitive speech services:
        try:
            audio_config = speechsdk.audio.AudioConfig(filename=filename)
            speech_recognizer = speechsdk.SpeechRecognizer(speech_config=self.speech_config, audio_config=audio_config)
            transcription = speech_recognizer.recognize_once_async().get()
        except Exception as e:
            print(f"error in transcription: {e}")

        if transcription.reason == speechsdk.ResultReason.RecognizedSpeech:
            print(f"transcripted text: {transcription.text}")
            transcription = transcription.text
        elif transcription.reason == speechsdk.ResultReason.NoMatch:
            # This occurs if the audio is silent or the service couldn't match it to any words.
            transcription - ""
        
        return self.text_prompt(transcription, temperature=temperature, max_tokens=max_tokens), transcription
    
    #response functionalities
    def generate_audio_response(self, text="Hello! this is a test audio."):
        
        
        # if self.stream:
        #     self.viseme_queue = queue.Queue()
        #     self.audio_queue = queue.Queue()
        # else:
        #     self.viseme_data = []
        
        try:
            result = self.synthesizer.speak_text_async(text).get()
        except Exception as e:
            print(f"error in transcription: {e}")
        

        if result.reason == speechsdk.ResultReason.SynthesizingAudioCompleted:
            print("\nSpeech synthesized successfully.")
        elif result.reason == speechsdk.ResultReason.Canceled:
            cancellation_details = result.cancellation_details
            print(f"Speech synthesis canceled: {cancellation_details.reason}")
            if cancellation_details.reason == speechsdk.CancellationReason.Error:
                print(f"Error details: {cancellation_details.error_details}")


    def on_synthesis_started(self, evt):
        """
        Callback function that is executed when the synthesis has just started.
        """
        print(f"\nSynthesis started for stream ID: {evt.result.stream_id}")
        if self.stream:
            self.viseme_queue.put({'signal': 'start', 'stream_id': evt.result.stream_id})
            self.audio_queue.put({'signal': 'start', 'stream_id': evt.result.stream_id})
    
    def on_synthesis_ended(self, evt):
        """
        Callback function that is executed when the synthesis has just started.
        """
        print(f"\nSynthesis ended for stream ID: {evt.result.stream_id}")
        if self.stream:
            self.viseme_queue.put({'signal': 'end', 'stream_id': evt.result.stream_id})
            self.audio_queue.put({'signal': 'end', 'stream_id': evt.result.stream_id})

    def on_viseme_received(self, evt):
        """
        Callback function that collects viseme information.
        """
        print(f"Viseme received: Viseme ID={evt.viseme_id}, Audio offset={(evt.audio_offset / 10000)}ms")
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
    
    def on_audio_chunk_received(self, evt):
        """
        Callback for the 'synthesizing' event. Puts audio chunks in the queue.
        """
        print(f"audio chunk: {evt.result}")
        if self.stream:
            self.audio_queue.put({'signal': 'stream', 'data': evt.result.audio_data})


if __name__ != "__main__":
    exit()

bot = chatBot(name="Joi")
print("Say 'exit' to close. \n Joi: Hi my name is Joi! your friendly AI assistant. How can I help you today?")

while True:
    #record()
    x = input("Me: ")
    reply, transcript = bot.audio_prompt(filename=f"samples/sample{x}.wav")
    #reply, transcript = "hello my name is joi", "what is your name?"
    bot.generate_audio_response(reply)
    print(f"Me: {transcript}")
    #if transcript.strip().lower() == "exit":
    #    print("Joi: Thank you!")
    #    break

    print(f"Joi: {reply}")
    break

# bot.generate_audio_response("Hello, my name is Joi")
# print("\n--- Verification Metrics ---")
# print(f"Audio chunks recieved: {bot.audio_queue.qsize()}")
# print(f"single chunk size: {sys.getsizeof(bot.audio_queue.get())}")
# print(f"Audio Queue Size: {sys.getsizeof(bot.audio_queue)} bytes")
# print(f"Viseme Queue Size (Events Received): {bot.viseme_queue.qsize()}")
# print("----------------------------")

























# main.py
import subprocess
import zmq
import json
import time
import os
from dotenv import load_dotenv
from time import sleep

load_dotenv()

class RenderController:
    """
    Manages the lifecycle of a Blender rendering subprocess and communication
    for real-time avatar control.
    """
    def __init__(self):
        """
        Initializes the controller with necessary paths.

        Args:
            blender_path (str): Path to the Blender executable.
            blend_file (str): Path to the .blend file to open.
            script_path (str): Path to the Python script for Blender to run.
        """
        self.blender_path = os.getenv("BLENDER_EXECUTABLE_PATH")
        self.blend_file = "rig3.blend"
        self.script_path = "blender_script.py"

        self.blender_process = None
        self.context = None
        self.data_socket = None
        self.blendshapes = ['viseme_sil', 'viseme_PP', 'viseme_FF', 'viseme_TH', 'viseme_DD', 'viseme_kk', 'viseme_CH', 'viseme_SS', 'viseme_nn', 'viseme_RR', 'viseme_aa', 'viseme_E', 'viseme_I', 'viseme_O', 'viseme_U', 'browDownLeft', 'browDownRight', 'browInnerUp', 'browOuterUpLeft', 'browOuterUpRight', 'eyeSquintLeft', 'eyeSquintRight', 'eyeWideLeft', 'eyeWideRight', 'jawForward', 'jawLeft', 'jawRight', 'mouthFrownLeft', 'mouthFrownRight', 'mouthPucker', 'mouthShrugLower', 'mouthShrugUpper', 'noseSneerLeft', 'noseSneerRight', 'mouthLowerDownLeft', 'mouthLowerDownRight', 'mouthLeft', 'mouthRight', 'eyeLookDownLeft', 'eyeLookDownRight', 'eyeLookUpLeft', 'eyeLookUpRight', 'eyeLookInLeft', 'eyeLookInRight', 'eyeLookOutLeft', 'eyeLookOutRight', 'cheekPuff', 'cheekSquintLeft', 'cheekSquintRight', 'jawOpen', 'mouthClose', 'mouthFunnel', 'mouthDimpleLeft', 'mouthDimpleRight', 'mouthStretchLeft', 'mouthStretchRight', 'mouthRollLower', 'mouthRollUpper', 'mouthPressLeft', 'mouthPressRight', 'mouthUpperUpLeft', 'mouthUpperUpRight', 'mouthSmileLeft', 'mouthSmileRight', 'tongueOut', 'eyeBlinkLeft', 'eyeBlinkRight']

    def start(self):
        """
        Launches Blender, waits for it to send blendshape data, and establishes
        a communication channel. Returns True on success, False on failure.
        """
        #print("Starting Render Controller...")
        self._launch_blender()
        if not self.blender_process:
            return False

        self.context = zmq.Context()

        # --- Wait for Blender's blendshape data signal ---
        ready_socket = self.context.socket(zmq.PULL)
        ready_socket.bind("tcp://*:5556")
        
        #print("Waiting for Blender to initialize and send blendshape data...")
        try:
            # This line will block until the JSON string is received
            blendshape_json = ready_socket.recv_string()
            
            # Parse the JSON string into the self.blendshapes dictionary
            self.blendshapes = json.loads(blendshape_json)

            #print("blender connection established.")
            # print("Available Blendshapes:")
            # # Pretty print the received dictionary
            # if self.blendshapes:
            #     for mesh, keys in self.blendshapes.items():
            #         print(f"  - {mesh}: {keys}")
            # else:
            #     print("  - No blendshapes found on the specified meshes.")
            # 

        except json.JSONDecodeError:
            print("Error: Failed to parse initial blendshape data from Blender")
            self.stop()
            return False
        except Exception as e:
            print(f"Error waiting for Blender's signal: {e}")
            self.stop()
            return False
        finally:
            ready_socket.close()

        # --- Connection successful, set up main data socket ---
        #print("Connecting for data transfer.")
        self.data_socket = self.context.socket(zmq.REQ)
        self.data_socket.connect("tcp://localhost:5555")
        sleep(5)
        return True

    def _launch_blender(self):
        """Internal method to start the Blender subprocess."""
        #print(f"Launching Blender from: {self.blender_path}")
        command = [
            self.blender_path,
            self.blend_file,
            "--python",
            self.script_path
        ]
        try:
            self.blender_process = subprocess.Popen(command)
            #print(f"Blender process started with PID: {self.blender_process.pid}")
        except FileNotFoundError:
            print(f"Error: Could not find Blender executable at the specified path.")
            self.blender_process = None
        except Exception as e:
            print(f"Error occurred while launching Blender: {e}")
            self.blender_process = None

    def send_blendshapes(self, shape_data):
        """
        Sends a dictionary of blendshape values to Blender.

        Args:
            shape_data (dict): A dictionary where keys are blendshape names
                               and values are their target values (0.0 to 1.0).
        
        Returns:
            bool: True if the message was sent and acknowledged, False otherwise.
        """
        if not self.data_socket:
            print("Error: Cannot send data. Controller is not connected.")
            return False
        
        try:
            self.data_socket.send_string(json.dumps(shape_data))
            reply = self.data_socket.recv_string()
            return reply == "OK"
        except zmq.ZMQError as e:
            print(f"Error during data transfer: {e}")
            return False

    def stop(self):
        """Shuts down the Blender process and cleans up network resources."""
        #print("Stopping Render Controller...")
        if self.data_socket:
            self.data_socket.close()
        if self.context:
            self.context.term()
        
        if self.blender_process:
            #print(f"Terminating Blender process (PID: {self.blender_process.pid}).")
            self.blender_process.terminate()
            self.blender_process.wait() # Wait for the process to fully close
        
        #print("controller shutdown complete.")


if __name__ == "__main__":

    # --- DEMONSTRATION ---
    controller = RenderController()

    if controller.start():
        print("\n--- Controller started successfully. Sending test data. ---")
        
        # You can now access the blendshapes like this:
        # print(controller.blendshapes)
        
        success = controller.send_blendshapes({"mouthSmile": 0.8, "jawOpen": 0.3})
        if success:
            print("Test blendshape sent and acknowledged by Blender.")
        else:
            print("Failed to send test message.")
            
        sleep(5)

        print("--- Test complete. Shutting down. ---\n")
        controller.stop()
    else:
        print("\n--- Failed to start the Render Controller. ---")












############################################ THREADING CLIENT BUT WITHOUT AZURE CALL THREADING
############################################
from openai import AzureOpenAI
import azure.cognitiveservices.speech as speechsdk
import httpx
from audio import record
import queue
import os
from dotenv import load_dotenv
import threading
load_dotenv()

"""
possible signals in audio and viseme queue:
start: indicates start of a new synthesis
end: indicates end of a synthesis
stream: synthesis is currently streaming
close: signals close of the controller process
"""

"""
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
    
        #create genAIHub LLM client
        try:
            http_client = httpx.Client(verify=False)
            self.LLM_client = AzureOpenAI(api_key=self.API_KEY,
                                api_version='2024-10-21',
                                azure_endpoint=self.LLM_ENDPOINT,
                                http_client=http_client)
        except Exception as e:
            print(f"Error creating LLM client: {e}")
            self.LLM_client = None
        
        # #genAIHub audio inference client
        # try:
        #     http_client = httpx.Client(verify=False)
        #     self.STT_client = AzureOpenAI(api_key=self.API_KEY,
        #                         api_version='2024-10-21',
        #                         azure_endpoint=self.STT_ENDPOINT,
        #                         http_client=http_client)
        # except Exception as e:
        #     print(f"Error creating whisper client: {e}")
        #     self.STT_client = None

        
        #Speech synthesizer (client)
        try:
            if self.stream:
                pull_stream = speechsdk.audio.PullAudioOutputStream()
                audio_config = speechsdk.audio.AudioConfig(stream=pull_stream)
            else:
                audio_config = speechsdk.audio.AudioOutputConfig(filename=speech_output)
            self.speech_config = speechsdk.SpeechConfig(subscription=self.SPEECH_KEY, endpoint=self.SPEECH_ENDPOINT)
            self.synthesizer = speechsdk.SpeechSynthesizer(speech_config=self.speech_config, audio_config=audio_config)
        except Exception as e:
            print(f"Error creating speech client: {e}")
            self.speech_config = None
            self.speech_synthesizer = None
        
        #connect callback functions to synthesizer
        self.synthesizer.synthesis_started.connect(self.on_synthesis_started)
        self.synthesizer.viseme_received.connect(self.on_viseme_received)
        self.synthesizer.synthesis_completed.connect(self.on_synthesis_ended)

        if self.stream:
            self.synthesizer.synthesizing.connect(self.on_audio_chunk_received)
            self.viseme_queue = queue.Queue()
            self.audio_queue = queue.Queue()
        else:
            self.viseme_data = []
        
        #give initial contexts and prompts.
        system_message = f"You are {role}. Your name is {name}. {tone}"
        self.conversation = [{"role": "system", "content": system_message}]
    
    #main running thread. holds the thread.
    def run(self):
        """
        The main loop for this worker thread. It waits for requests and processes them.
        """
        while True:
            task = self.task_queue.get()
            if task is None:
                continue
            elif task['signal']=="close": # Shutdown signal
                break
            elif task['function']=="audio_prompt":
                data = task['data']
                self._audio_prompt(data['filename'], data['temperature'], data['max_tokens'])
    
    def close(self):
        """close the worker thread."""
        self.task_queue.put({'signal': 'close'})
        self.join()
        print("stopped client thread")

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
            print(f"An error occurred during AI response generation: {e}")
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
        #     print(f"error in transcription: {e}")
        #     return '', ''

        #for going through cognitive speech services:
        try:
            audio_config = speechsdk.audio.AudioConfig(filename=filename)
            speech_recognizer = speechsdk.SpeechRecognizer(speech_config=self.speech_config, audio_config=audio_config)
            transcription = speech_recognizer.recognize_once_async().get()
        except Exception as e:
            print(f"error in transcription: {e}")

        if transcription.reason == speechsdk.ResultReason.RecognizedSpeech:
            print(f"transcripted text: {transcription.text}")
            transcription = transcription.text
        elif transcription.reason == speechsdk.ResultReason.NoMatch:
            # This occurs if the audio is silent or the service couldn't match it to any words.
            transcription = ""

        if not audio_response:
            return self.text_prompt(transcription, temperature=temperature, max_tokens=max_tokens), transcription
        else:
            text_response = self.text_prompt(transcription, temperature=temperature, max_tokens=max_tokens)
            self.generate_audio_response(text=text_response)
    
    #response functionalities
    def generate_audio_response(self, text="Hello! this is a test audio."):
        
        
        # if self.stream:
        #     self.viseme_queue = queue.Queue()
        #     self.audio_queue = queue.Queue()
        # else:
        #     self.viseme_data = []
        
        try:
            result = self.synthesizer.speak_text_async(text)
        except Exception as e:
            print(f"error in transcription: {e}")
        

        if result.reason == speechsdk.ResultReason.SynthesizingAudioCompleted:
            print("\nSpeech synthesized successfully.")
        elif result.reason == speechsdk.ResultReason.Canceled:
            cancellation_details = result.cancellation_details
            print(f"Speech synthesis canceled: {cancellation_details.reason}")
            if cancellation_details.reason == speechsdk.CancellationReason.Error:
                print(f"Error details: {cancellation_details.error_details}")


    def on_synthesis_started(self, evt):
        """
        Callback function that is executed when the synthesis has just started.
        """
        print(f"\nSynthesis started for stream ID: {evt.result.stream_id}")
        if self.stream:
            self.viseme_queue.put({'signal': 'start', 'stream_id': evt.result.stream_id})
            self.audio_queue.put({'signal': 'start', 'stream_id': evt.result.stream_id})
    
    def on_synthesis_ended(self, evt):
        """
        Callback function that is executed when the synthesis has just started.
        """
        print(f"\nSynthesis ended for stream ID: {evt.result.stream_id}")
        if self.stream:
            self.viseme_queue.put({'signal': 'end', 'stream_id': evt.result.stream_id})
            self.audio_queue.put({'signal': 'end', 'stream_id': evt.result.stream_id})

    def on_viseme_received(self, evt):
        """
        Callback function that collects viseme information.
        """
        print(f"Viseme received: Viseme ID={evt.viseme_id}, Audio offset={(evt.audio_offset / 10000)}ms")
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
    
    def on_audio_chunk_received(self, evt):
        """
        Callback for the 'synthesizing' event. Puts audio chunks in the queue.
        """
        print(f"audio chunk: {evt.result}")
        if self.stream:
            self.audio_queue.put({'signal': 'stream', 'data': evt.result.audio_data})


# bot.generate_audio_response("Hello, my name is Joi")
# print("\n--- Verification Metrics ---")
# print(f"Audio chunks recieved: {bot.audio_queue.qsize()}")
# print(f"single chunk size: {sys.getsizeof(bot.audio_queue.get())}")
# print(f"Audio Queue Size: {sys.getsizeof(bot.audio_queue)} bytes")
# print(f"Viseme Queue Size (Events Received): {bot.viseme_queue.qsize()}")
# print("----------------------------")

if __name__=="__main__":
    import time
    bot = ChatBot()
    bot.start()

    output_file = "samples/sample1.wav"

    bot.audio_prompt(filename=output_file)

    # --- 3. Wait and then Cleanly Shut Down ---
    time.sleep(10) # Adjust duration as needed

    bot.close()