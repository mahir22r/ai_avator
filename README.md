# Real-time AI Avatar Chatbot

This project is a real-time AI avatar chatbot that uses Azure AI services for natural language interaction and Blender for 3D rendering. The application captures user audio, transcribes it to text, generates a response using a large language model (LLM), synthesizes the response back into audio, and animates a 3D avatar with accurate lip-syncing in real-time.

## Table of Contents
1.  [Overview](#overview)
2.  [System Architecture](#system-architecture)
3.  [Features](#features)
4.  [Technical Deep Dive](#technical-deep-dive)
    * [main.py: The Orchestrator](#mainpy-the-orchestrator)
    * [AI.py: The Brains](#aipy-the-brains)
    * [controller.py: The Puppet Master](#controllerpy-the-puppet-master)
    * [blender_script.py: The Renderer](#blender_scriptpy-the-renderer)
    * [rig3.blend: The Avatar](#rig3blend-the-avatar)
5.  [Setup and Installation](#setup-and-installation)
    * [Prerequisites](#prerequisites)
    * [Configuration](#configuration)
6.  [How to Run](#how-to-run)
7.  [Customization](#customization)

## Overview

The core functionality of this project is to create a seamless, real-time conversational experience with a 3D avatar. The system is designed with a modular, multi-threaded architecture to handle complex tasks like AI processing and 3D rendering concurrently without performance bottlenecks.

The workflow is as follows:
1.  The user provides an audio prompt.
2.  The system transcribes the audio to text using Azure Speech-to-Text.
3.  The transcribed text is sent to the Azure OpenAI service to generate a conversational response.
4.  This text response is streamed to Azure Text-to-Speech service, which generates both the audio stream and a corresponding stream of visemes (facial muscle positions for speech) in real-time.
5.  The `RenderController` receives the audio and viseme data. It schedules the animation of the avatar's face based on the visemes and plays the audio in sync.
6.  Blender, running as a background process, receives animation data, renders the avatar frame-by-frame, and streams the video back.

## Basic Architecture

The application is broken down into three main components that communicate via thread-safe queues and ZeroMQ (ZMQ) messaging sockets.

1.  **AI Thread (`AI.py`)**: Handles all interactions with Azure AI services. It takes an audio file, processes it through the entire AI pipeline (STT -> LLM -> TTS + Visemes), and places the resulting audio chunks and viseme data into shared queues.
2.  **Controller Thread (`controller.py`)**: Acts as the central bridge. It reads from the shared queues, processes the viseme data into blendshape values (the specific inputs that control the 3D model's facial expressions), manages synchronized audio playback, and communicates with the Blender instance.
3.  **Blender Process (`blender_script.py`)**: Runs as a separate process managed by the Controller. It listens for blendshape data via a ZMQ socket, applies these transformations to the 3D model, and renders the updated view.

This decoupled, multi-threaded architecture ensures that the AI can be processing the next response while the controller is animating the current one, leading to a fluid and responsive user experience.

## Features

* **Real-time Audio**: Captures and processes user audio prompts.
* **Azure Speech-to-Text**: High-accuracy transcription of user speech.
* **Azure OpenAI Integration**: Leverages powerful LLMs for intelligent, context-aware responses.
* **Real-time Streaming TTS**: Synthesizes speech from text and begins playback with minimal latency.
* **Viseme-based Lip Sync**: Generates highly accurate lip-sync animations by mapping speech phonemes to facial blendshapes.
* **Blender Integration**: Uses Blender's powerful rendering engine for high-fidelity 3D avatar visualization.
* **Modular and Thread-Safe**: A robust, multi-threaded architecture ensures smooth, concurrent operation.

## Technical Deep Dive

This section provides a detailed explanation of each component in the project.

### `main.py`: The Orchestrator

This is the main entry point of the application. Its responsibilities are:
* Initialize the `ChatBot` from `AI.py`.
* Initialize the `RenderController` from `controller.py`.
* Link the two components by passing the `ChatBot`'s output queues (`audio_queue`, `viseme_queue`) as input to the `RenderController`.
* Start both threads in the correct order, waiting for each to signal that it's ready.
* Provide a simple interface for sending audio prompts to the `ChatBot`.
* Manage the graceful shutdown of all threads and processes.

### `AI.py`: The Brains

The `ChatBot` class encapsulates all the artificial intelligence and cloud service interactions.

* **Threading**: It runs in its own thread to avoid blocking the main application while waiting for API responses.
* **Azure OpenAI Client**: Manages the connection to the Azure OpenAI service to generate text responses from the LLM. The bot's persona (`name`, `role`, `tone`) can be configured here.
* **Azure Speech Service**:
    * **Transcription**: Uses `speechsdk.SpeechRecognizer` to convert the user's audio prompt from a file into text.
    * **Synthesis**: Uses `speechsdk.SpeechSynthesizer` to convert the LLM's text response into an audio stream.
* **Viseme Generation**: Critically, while synthesizing audio, it subscribes to the `viseme_received` event. This event provides the viseme ID and its corresponding timestamp in the audio stream, which is essential for perfect lip-sync.
* **Data Queues**:
    * `audio_queue`: Audio data from the TTS service is pushed into this queue in chunks.
    * `viseme_queue`: Viseme data (ID and offset) is pushed here.
    * Special signals (`'start'`, `'end'`, `'close'`) are used in the queues to manage the state of the data stream between threads.

### `controller.py`: The Puppet Master

The `RenderController` class is the heart of the real-time animation system. It synchronizes the AI's output with the Blender render.

* **Blender Process Management**: It launches Blender as a headless background process using `subprocess.Popen`, loading the specified `.blend` file and executing `blender_script.py`.
* **ZMQ Communication**:
    * It sets up a `zmq.PUB` (publish) socket to send blendshape data to Blender.
    * A `zmq.SUB` (subscribe) socket could be used for return communication if needed (though the current implementation sends rendered frames back via a separate socket).
* **Animation Logic**:
    * The main `run()` loop continuously checks the input queues for new data.
    * When a `'start'` signal is received, it prepares to handle a new stream of visemes and audio.
    * It maps the incoming viseme IDs to a dictionary of blendshape values. For example, viseme ID `1` might correspond to raising the `jawOpen` blendshape to `0.8`.
    * It implements smooth transitions between visemes by interpolating blendshape values over time, preventing jerky movements.
    * It also adds subtle, randomized animations like blinking and head movement to make the avatar appear more lifelike.
* **Audio/Video Sync**:
    * It uses `pyaudio` to stream the audio chunks received from the `audio_queue`.
    * The timing of the viseme animations is driven by the timestamps received from the `AI` module, ensuring the mouth movements are perfectly synchronized with the spoken words.

### `blender_script.py`: The Renderer

This script is not run directly by the user but is executed by the Blender instance launched by the `controller`.

* **Dependency Management**: It includes a clever `ensure_package` function that checks for required Python packages (`zmq`, `numpy`) within Blender's isolated Python environment and installs them using `pip` if they are missing.
* **ZMQ Listener**: It sets up a `zmq.SUB` socket that subscribes to the data channel opened by the `controller`.
* **Modal Operator**: It registers a `ZMQListenerOperator` in Blender. This is a special class that can run continuously in the background, checking for new messages without freezing the Blender UI.
    * The `modal()` method is called repeatedly by a timer. On each call, it checks the ZMQ socket for new blendshape data in a non-blocking way.
    * When data is received, it parses the JSON string and applies the blendshape values to the designated mesh objects in the scene (e.g., `"Wolf3D_Head"`).
    * The `bpy.data.shape_keys["Key"].key_blocks['jawOpen'].value = 0.8` command is used to manipulate the shape keys (blendshapes).
* **Frame Streaming**: After applying new blendshapes, it renders the current viewport using `bpy.ops.render.opengl` and sends the resulting image data back to the controller via a separate ZMQ socket.

### `rig3.blend`: The Avatar

This is the source file for the 3D model. It contains:
* A 3D mesh for the avatar.
* A set of "Shape Keys" (also known as blendshapes or morph targets). These are pre-sculpted facial expressions (e.g., mouth open, smile, eyebrows raised) that can be blended together. The names of these shape keys (e.g., `jawOpen`, `mouthSmile`, `eyesClosed`) must match the keys used in the `controller.py` blendshape dictionary.

## Setup and Installation

Follow these steps to set up and run the project.

### Prerequisites

1.  **Python 3.8+**: Ensure you have a compatible version of Python installed.
2.  **Blender 4.2+**: The project is designed for a modern version of Blender. You can download it from the [official website](https://www.blender.org/download/).
3.  **Microsoft Azure Account**: You will need an Azure account with access to:
    * Azure OpenAI Service
    * Azure Cognitive Services (for Speech)

### Configuration

1.  **Clone the Repository**:
    ```bash
    git clone https://github.com/Aniket-Jagtap_volvo/GenAIhub-Avatar-Joi-POC.git
    cd GenAIhub-Avatar-Joi-POC
    ```

2.  **Set up Python Environment**:
    It is highly recommended to use a virtual environment.
    ```bash
    python -m venv venv
    venv/Scripts/activate
    pip install -r requirements.txt
    ```

3.  **Create `.env` File**:
    Create a file named `.env` in the root of the project directory and populate it with your Azure credentials and the path to your Blender executable.

    ```env
    #env file template

    #genAI hub key
    API_KEY = 'xxxxxxxxxxxxxxxxx'

    LLM_MODEL_NAME = 'xxxxxxxxxxxxxxxxxxxxxxxx'
    LLM_ENDPOINT = 'https://api.volvogenaihubqa.xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx'

    STT_MODEL_NAME = 'xxxxxxxxxxxxxxxxxxxxxx'
    STT_ENDPOINT = 'https://api.volvogenaihubqa.xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx'

    #cognitive speech services key
    SPEECH_KEY = 'xxxxxxxxxxxxxxxxxxx'
    SPEECH_ENDPOINT = 'https://xxxxxxxxxxxxx.cognitiveservices.azure.com/'

    #Note: Does not support Blender versions higher than blender 4.2
    BLENDER_EXECUTABLE_PATH = 'C:/Program Files/Blender Foundation/Blender 4.2/blender.exe'
    ```

## How to Run

1.  **Activate the Virtual Environment**:
    ```bash
    venv/Scripts/activate
    ```

2.  **Run the Main Script**:
    ```bash
    python main.py
    ```

3.  **Operation**:
    * Upon running, a Blender window should open, and you will see log messages in your console indicating that the `RenderController` and `ChatBot` are ready.
    * The `main.py` script will then automatically send a pre-recorded audio file (`samples/sample3.wav`) as a sample prompt.
    * You will see the avatar in the Blender window start to speak and animate in response.
    * The program will run through a few sample prompts and then gracefully shut down.

## Current Issues and Next Steps in Dev

This section outlines the current known issues, challenges, and the development roadmap for making the avatar fully interactive and web-ready.

1.  **Broken Offscreen Rendering in Blender**
    * **Issue**: The `blender_script.py` attempts to use offscreen buffering to render frames without a visible window. This process is currently broken due to GPU API-related issues, leading to malformed or empty frames being placed into the output video queue.
    * **Solution Path**: The immediate solution is to find a more robust way to capture the rendered frames. This could involve:
        * Debugging the GPU/OpenGL context issues within Blender's Python environment.
        * Taking an alternative approach, such as running Blender with a visible window and programmatically "scraping" the output from the screen. One potential implementation for this involves containerizing the entire application to isolate the Blender window, making it easier to capture its output reliably.

2.  **Web Server and WebRTC Integration**
    * **Next Step**: To move the avatar to the web, the output audio and video queues need to be processed by a dedicated web server.
    * **Implementation**: This server will be responsible for taking the raw audio and video frame data from the Python application and streaming it over the internet using WebRTC. WebRTC is the ideal protocol for this as it's designed for low-latency, real-time peer-to-peer communication, which is essential for a responsive experience. The data will be sent to a simple JavaScript frontend that can receive and display the streams.

3.  **Enabling Full Web-Based Interaction**
    * **Final Step**: The last piece for web readiness is to complete the feedback loop. The web server must be enhanced to receive requests from the frontend.
    * **Implementation**: The frontend will capture user audio via the browser's microphone API and send it to the server. The server will then feed this audio data into the existing `ChatBot`'s `audio_prompt` workflow. This will connect all the components, allowing a user on a website to speak to the avatar and receive a real-time, animated response, creating a fully interactive web-based experience.