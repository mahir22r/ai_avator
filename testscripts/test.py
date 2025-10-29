import os
from openai import AzureOpenAI
OPENAI_SDK_ENDPOINT = "https://api.volvogenaihubqa.volvogroup.net/azure-openai-data-inference"
GENAIHUB_API_KEY = "d0c9b5828e5647abae87139869ccbe4b"

# replace the GENAIHUB_API_KEY with your actual API key  
client = AzureOpenAI(
    api_key=GENAIHUB_API_KEY,  
    api_version="2024-06-01",
    azure_endpoint = OPENAI_SDK_ENDPOINT
)

deployment_id = "whisper_rg-swc_001" #This will correspond to the custom name you chose for your deployment when you deployed a model."
audio_test_file = "sample1.wav" # audio files format : mp3, mp4, wav

result = client.audio.transcriptions.create(
    file=open(audio_test_file, "rb"),            
    model=deployment_id
)

print(result)