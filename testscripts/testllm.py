from openai import AzureOpenAI
import httpx
import os
from dotenv import load_dotenv

load_dotenv()

API_KEY = 'd0c9b5828e5647abae87139869ccbe4b'

LLM_MODEL_NAME = 'gpt-4o-mini_dz-eu_2024-07-08'
LLM_ENDPOINT = 'https://api.volvogenaihubqa.volvogroup.net/azure-openai-data-inference/openai/deployments/gpt-4o-mini_dz-eu_2024-07-08/chat/completions?api-version=2025-01-01-preview'

try:
    http_client = httpx.Client(verify=False)
    LLM_client = AzureOpenAI(api_key=API_KEY,
                        api_version='2024-10-21',
                        azure_endpoint=LLM_ENDPOINT,
                        http_client=http_client)
except Exception as e:
    print(f"Error creating LLM client: {e}")
    LLM_client = None

system_message = f"You are Joi."
conversation = [{"role": "system", "content": system_message}]


response = LLM_client.chat.completions.create(
                model=LLM_MODEL_NAME,
                messages=(conversation + [{"role": "user", "content": "hello there! what is your name?"}]),
                max_tokens=50,
                temperature=0.7,
                stream=False
            )

print(response.choices[0].message.content)